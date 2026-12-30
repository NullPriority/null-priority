from __future__ import annotations

"""Typed multi-event subscriptions for one triggered semantic program."""

import copy
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..cast_event_type_model import PHYSICAL_CARD_EVENT_FIELD
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
    FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
    GREATEST_ARTIFACT_MANA_VALUE_CAPABILITY, FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec, FixedPublicStateFact,
    greatest_artifact_mana_value_condition, greatest_artifact_mana_value_condition_dependencies,
)
from ..controller_creature_keyword_absence import (
    CONTROLLER_CREATURE_KEYWORD_ABSENCE_COVERAGE, ControllerCreatureKeywordAbsence,
    is_controller_creature_keyword_absence, is_controller_end_step_schedule,
)
from ..death_keyword_absence import (
    DEATH_KEYWORD_ABSENCE_COVERAGE, DeathKeywordAbsence, is_death_keyword_absence,
)
from ..dungeon_progress import DUNGEON_COMPLETED_EVENT, DUNGEON_VENTURE_CAPABILITY
from ..errors import GameRuleError
from ..face_up_effect_model import (
    FACE_DOWN_ENTRY_CAPABILITY, FACE_DOWN_ENTRY_FIELD,
    TURN_FACE_UP_ACTOR_CAPABILITY, TURN_FACE_UP_ACTOR_FIELD, TURN_FACE_UP_EVENT,
)
from ..native_rules import native
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from ..util import stable_json
from ..scheduled_player import (
    UPKEEP_HAND_COUNT_CAPABILITY, UpkeepParticipantHandCondition,
    is_upkeep_hand_condition, upkeep_hand_condition_holds,
)
from .scheduled_player_shapes import SCHEDULED_PLAYER_CAPABILITY, is_upkeep_participant_schedule


def prowess_fragment_count(fragments):
    from ..ability_fragments import (
        SpellCastKeywordTriggerKind, SpellCastKeywordTriggerSpec, canonical_ability_fragments,
    )

    return sum(
        isinstance(fragment, SpellCastKeywordTriggerSpec) and fragment.kind is SpellCastKeywordTriggerKind.PROWESS
        for fragment in canonical_ability_fragments(fragments)
    )


def cast_source_requires_full_discovery(source, programs, characteristics):
    """Retain special, unverified, or granted-Prowess observers on a cast."""
    if characteristics is None or getattr(source, "object_kind", None) == "emblem":
        return True
    fragments = characteristics.get("ability_fragments", ())
    if type(fragments) not in (list, tuple) or type(programs) not in (list, tuple):
        return True

    from ..semantics import SemanticProgram
    from ..state_trigger_model import STATE_TRIGGER_EVENT

    if any(not isinstance(program, SemanticProgram) or program.trust_level != "trusted"
           or program.event == STATE_TRIGGER_EVENT for program, _ in programs):
        return True
    try:
        return bool(prowess_fragment_count(fragments))
    except (AttributeError, KeyError, TypeError, ValueError):
        return True


LEGACY_GREATEST_ARTIFACT_MANA_VALUE_FIELD = "source_controller_controls_highest_artifact_mana_value"

CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY = "trigger.event.controller_food_sacrifice_group"
CONTROLLER_FOOD_SACRIFICE_GROUP_VARIANT = "controller_sacrifices_food"
OWNED_ZONE_EXILE_EVENT = "card.exiled_from_library_or_graveyard.v1"
OWNED_ZONE_EXILE_VARIANT = "one_or_more_controller_cards_exiled_from_library_or_graveyard"
OWNED_ZONE_EXILE_CAPABILITY = "trigger.event.owned_library_graveyard_exile_batch"
NONDEATH_DEPARTURE_CAPABILITY = "trigger.event.grouped_other_controlled_creature_nondeath_departure"
NONDEATH_DEPARTURE_TEMPLATE = "grouped-other-controlled-creature-nondeath-departure-draw-v1"


def controller_food_sacrifice_group_condition():
    return {"all": [
        {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["artifact"]},
        {"field": "subtypes", "op": "contains_any", "value": ["food"]},
    ]}


def controller_food_sacrifice_group_dependencies(program):
    matched = thaw_value(program.event_condition) == controller_food_sacrifice_group_condition()
    if not matched and CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY not in program.capability_dependencies:
        return ()
    if (not matched or (program.event, program.active_zone) != ("permanent.sacrificed", "battlefield")
            or "one_or_more_event_batch" not in program.coverage):
        raise ValueError("Grouped Food sacrifices require the controller's actual sacrifice batch and Food facts")
    return (CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY, "trigger.event.normalized_zone_change")


def owned_zone_exile_condition():
    return {"field": "owner", "op": "eq", "value": "$source.controller"}


NONDEATH_EXPERIENCE_CAPABILITY = "trigger.result.grouped_nondeath_departure_experience"
NONDEATH_EXPERIENCE_TEMPLATE = "grouped-controlled-nondeath-departure-experience-v1"


def grouped_nondeath_departure_condition(*, excludes_source=True):
    from ..zone_trigger_events import BATTLEFIELD_NONDEATH_DESTINATIONS

    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        *([{"field": "card", "op": "ne", "value": "$source.ref"}] if excludes_source else []),
        {"field": "to", "op": "in", "value": list(BATTLEFIELD_NONDEATH_DESTINATIONS)},
    ]}


_FIXED_CONTROLLER_DRAW = {"op": "draw", "player": "$controller", "count": 1, "private": True}


def _iter_condition_nodes(value: Any, *, field: str | None = None):
    if isinstance(value, Mapping):
        if field is None or value.get("field") == field:
            yield value
            if field is not None:
                return
        for child in value.values():
            yield from _iter_condition_nodes(child, field=field)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _iter_condition_nodes(child, field=field)


def _is_simple_untargeted_program(
    program, *, event: str, active_zone: str = "battlefield", allow_limit: bool = False,
) -> bool:
    return (
        (program.event, program.active_zone) == (event, active_zone)
        and program.target_schema is None
        and program.cost_schema is None
        and not program.handlers
        and (allow_limit or program.trigger_limit is None)
    )


def _is_truthy_public_state_leaf(leaf: Mapping[str, Any]) -> bool:
    return (
        set(leaf) == {"field", "op", "value", "condition"}
        and leaf["op"] == "truthy"
        and leaf["value"] is True
    )


def _grouped_nondeath_dependencies(
    program, *, excludes_source: bool, capability: str, template: str,
    effect_matches, error_message: str, tail_capability: str,
):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    matches = (program.event == "permanent.leave"
               and thaw_value(program.event_condition) == grouped_nondeath_departure_condition(excludes_source=excludes_source))
    if (not matches and capability not in program.capability_dependencies
            and getattr(program, "provenance", {}).get("template_id") != template):
        return ()
    if (not matches or program.active_zone != "battlefield"
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"} <= set(program.coverage)
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or not effect_matches(program.effects)):
        raise ValueError(error_message)
    return (capability, "trigger.event.normalized_zone_change",
            "trigger.event.qualified_zone_change", "trigger.effect.fixed_event",
            "trigger.placement.apnap", tail_capability)


def grouped_nondeath_departure_dependencies(program):
    return _grouped_nondeath_dependencies(
        program,
        excludes_source=True,
        capability=NONDEATH_DEPARTURE_CAPABILITY,
        template=NONDEATH_DEPARTURE_TEMPLATE,
        effect_matches=lambda effects: (
            thaw_value(effects) == [_FIXED_CONTROLLER_DRAW]
            and type(effects[0].get("count")) is int and effects[0].get("private") is True
        ),
        error_message="Grouped nondeath departure requires one fixed draw from its original battlefield movement",
        tail_capability="zone.draw.library_to_hand",
    )


def grouped_nondeath_experience_dependencies(program):
    from .experience_results import controller_experience_counter_effect

    return _grouped_nondeath_dependencies(
        program,
        excludes_source=False,
        capability=NONDEATH_EXPERIENCE_CAPABILITY,
        template=NONDEATH_EXPERIENCE_TEMPLATE,
        effect_matches=lambda effects: (
            len(effects) == 1
            and type(effects[0].get("amount")) is int
            and FrozenMap(effects[0]) == FrozenMap(controller_experience_counter_effect())
        ),
        error_message="Grouped nondeath experience requires the original controlled departure and one experience counter",
        tail_capability="counter.producer.fixed_player_effect",
    )


def grouped_zone_event_dependencies(program):
    required = (*controller_food_sacrifice_group_dependencies(program),
                *grouped_nondeath_departure_dependencies(program), *grouped_nondeath_experience_dependencies(program))
    if program.event != OWNED_ZONE_EXILE_EVENT and OWNED_ZONE_EXILE_CAPABILITY not in program.capability_dependencies:
        return required
    if ((program.event, program.active_zone) != (OWNED_ZONE_EXILE_EVENT, "battlefield")
            or "one_or_more_event_batch" not in program.coverage
            or thaw_value(program.event_condition) != owned_zone_exile_condition()
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("Owned-zone exile requires one grouped controller-relative battlefield trigger")
    return (*required, OWNED_ZONE_EXILE_CAPABILITY, "trigger.event.normalized_zone_change")


EVENT_SUBSCRIPTIONS_FIELD = "event_subscriptions"
LAND_PLAY_EVENT = "land.played"
DRAW_EXCEPT_FIRST_OWN_STEP_EVENT = "card.draw_except_first_draw_step"
PHYSICAL_CARD_PLAY_TEMPLATE = "fixed-physical-card-play-trigger-v1"
PHYSICAL_EXILE_PLAY_TREASURE_TEMPLATE = "fixed-physical-exile-play-treasure-v1"
EXILE_PLAY_PROTECTION_TEMPLATE = "physical-exile-play-source-protection-v1"
EXILE_PLAY_PROTECTION_CAPABILITY = "trigger.play_from_exile.self_indestructible_eot"
EXILE_PLAY_PROTECTION_DEPENDENCIES = (
    EXILE_PLAY_PROTECTION_CAPABILITY, "trigger.event.normalized_public_action",
    "trigger.event.normalized_spell_cast", "trigger.subscription.fixed_multi_event",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
    "continuous.resolution.fixed_characteristics_until_end_of_turn", "permanent.indestructible.ordinary",
)
PLAYED_LAND_REFERENCE_FIELD = "played_land_reference"
LEGENDARY_PLAY_DRAW_LIFE_CAPABILITY = "trigger.subscription.controlled_legendary_land_or_spell"
LEGENDARY_LAND_PLAY_FIELD = "committed_legendary_land_play"
LEGENDARY_PLAY_DRAW_LIFE_TEMPLATE = "fixed-counter-legendary-land-play-or-cast-draw-loss-v1"
LEGENDARY_PLAY_DRAW_LIFE_DEPENDENCIES = (
    LEGENDARY_PLAY_DRAW_LIFE_CAPABILITY, "trigger.event.normalized_public_action", "trigger.event.normalized_spell_cast",
    "trigger.subscription.fixed_multi_event", "trigger.effect.fixed_event", "trigger.placement.apnap",
    "resolution.effect_sequence.fixed_controller", "zone.draw.library_to_hand", "life.change.effect",
)
OTHER_LAND_PLAY_SACRIFICE_TEMPLATE = "fixed-other-land-play-source-sacrifice-v1"
OTHER_LAND_PLAY_SACRIFICE_CAPABILITY = "trigger.event.other_land_play_source_sacrifice"
COMBAT_PARTICIPANT_DAMAGE_VARIANT = "creature_attacks_or_blocks_damage"
COMBAT_PARTICIPANT_DAMAGE_TRIGGER_TEMPLATE = "fixed-counter-combat-participant-damage-v1"
COMBAT_PARTICIPANT_DAMAGE_PROGRAM_TEMPLATE = COMBAT_PARTICIPANT_DAMAGE_TRIGGER_TEMPLATE.replace(
    "fixed-counter-", "fixed-typed-effect-", 1,
)
COMBAT_PARTICIPANT_DAMAGE_EVENT_CAPABILITIES = (
    "trigger.event.normalized_public_action", "trigger.subscription.fixed_multi_event",
)
GRAVEYARD_DEPARTURE_LOOKBACK_EVENT = "card.leave_graveyard.lookback.v1"
GRAVEYARD_CREATURE_TRANSITIONS_TEMPLATE = "fixed-counter-graveyard-creature-transitions-v1"
GRAVEYARD_CREATURE_TRANSITIONS_VARIANT = "graveyard_creature_transitions_damage"
CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_TEMPLATE = "fixed-counter-creature-death-or-library-graveyard-v1"
CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_VARIANT = "creature_dies_or_library_creature_to_graveyard"
GRAVEYARD_DEPARTURE_LOOKBACK_CAPABILITY = "trigger.event.normalized_zone_change"
_GRAVEYARD_CREATURE_TRANSITION_CAPABILITIES = (
    GRAVEYARD_DEPARTURE_LOOKBACK_CAPABILITY, "trigger.subscription.fixed_multi_event",
    "trigger.placement.apnap", "trigger.effect.fixed_event",
)


OPPONENT_ATTACK_DRAW_CAST_TEMPLATE = "fixed-counter-opponent-attack-draw-cast-v1"
OPPONENT_ATTACK_DRAW_CAST_VARIANT = "opponent_attacks_or_draws_or_casts_second"
OPPONENT_ATTACK_DRAW_CAST_DEPENDENCIES = (
    "trigger.subscription.fixed_multi_event",
    "trigger.event.direct_player_attack",
    "trigger.event.normalized_card_draw",
    "trigger.event.normalized_spell_cast",
)


def opponent_attack_draw_cast_condition():
    from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition

    return fixed_event_subscription_condition((
        FixedEventSubscription(DIRECT_PLAYER_ATTACK_EVENT,
                               direct_player_attack_condition("opponent_attacks_controller_with_two")),
        FixedEventSubscription("card.second_draw", {"field": "player", "op": "ne", "value": "$source.controller"}),
        FixedEventSubscription("spell.cast", {"all": [
            {"field": "controller", "op": "ne", "value": "$source.controller"},
            {"field": "caster_spell_number", "op": "eq", "value": 2},
        ]}),
    ))


def opponent_attack_draw_cast_runtime_dependencies(program, subscriptions):
    from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT

    expected = opponent_attack_draw_cast_condition()
    canonical = stable_json(thaw_value(program.event_condition)) == stable_json(expected)
    template = OPPONENT_ATTACK_DRAW_CAST_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1)
    if not canonical and template not in str(program.provenance.get("template_id") or ""):
        return ()
    if (not canonical or subscriptions is None
            or not _is_simple_untargeted_program(program, event=DIRECT_PLAYER_ATTACK_EVENT)
            or stable_json(thaw_value(program.effects)) != stable_json([_FIXED_CONTROLLER_DRAW])):
        raise ValueError("The opponent event draw requires all three exact public subscriptions")
    return OPPONENT_ATTACK_DRAW_CAST_DEPENDENCIES


class EventSubscriptionError(ValueError):
    """A serialized fixed multi-event subscription is malformed."""


def physical_card_play_event_condition(*, from_exile: bool = False) -> dict[str, Any]:
    facts = [{"field": PHYSICAL_CARD_EVENT_FIELD, "op": "eq", "value": True}]
    if from_exile:
        facts.append({"field": "from", "op": "eq", "value": "exile"})
    subscriptions = tuple(
        FixedEventSubscription(event, {"all": [
            {"field": actor, "op": "eq", "value": "$source.controller"}, *facts,
        ]})
        for event, actor in ((LAND_PLAY_EVENT, "player"), ("spell.cast", "controller"))
    )
    return fixed_event_subscription_condition(subscriptions)


def other_land_play_condition() -> dict[str, Any]:
    return {"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": PHYSICAL_CARD_EVENT_FIELD, "op": "eq", "value": True},
        {"field": PLAYED_LAND_REFERENCE_FIELD, "op": "truthy", "value": True},
        {"field": PLAYED_LAND_REFERENCE_FIELD, "op": "ne", "value": "$source.ref"},
    ]}


def _contains_physical_card_fact(value: Any) -> bool:
    return any(
        node.get("field") in (PHYSICAL_CARD_EVENT_FIELD, PLAYED_LAND_REFERENCE_FIELD)
        for node in _iter_condition_nodes(value)
    )


def legendary_land_or_cast_condition():
    return fixed_event_subscription_condition((
        FixedEventSubscription(LAND_PLAY_EVENT, {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": LEGENDARY_LAND_PLAY_FIELD, "op": "eq", "value": True},
        ]}),
        FixedEventSubscription("spell.cast", {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
        ]}),
    ))


def legendary_play_draw_life_dependencies(program):
    if (LEGENDARY_PLAY_DRAW_LIFE_CAPABILITY not in program.capability_dependencies
            and not native.legendary_play_mentions_leaf(program.event_condition, LEGENDARY_LAND_PLAY_FIELD)):
        return ()
    if (stable_json(program.event_condition) != stable_json(legendary_land_or_cast_condition())
            or not native.closed_legendary_play_draw_life(program)):
        raise EventSubscriptionError("Legendary play and cast require their original two subscriptions and ordered controller draw/loss")
    return LEGENDARY_PLAY_DRAW_LIFE_DEPENDENCIES


def committed_legendary_land_play(host, condition, source, context):
    reference = native.legendary_land_ref(condition, context, LEGENDARY_LAND_PLAY_FIELD,
                                          PLAYED_LAND_REFERENCE_FIELD, source.controller)
    if reference is None:
        return False
    try:
        played = host._resolve_object(source.controller, reference, zones={"battlefield"})
    except GameRuleError:
        return False
    characteristics = host._effective_card_data(played)
    types, _subtypes, supertypes = host._type_parts(str(characteristics.get("type_line") or ""))
    return native.committed_legendary_land_type(types, supertypes)


def physical_card_play_runtime_dependencies(program) -> tuple[str, ...]:
    template = program.provenance.get("template_id")
    if (template == EXILE_PLAY_PROTECTION_TEMPLATE
            or EXILE_PLAY_PROTECTION_CAPABILITY in program.capability_dependencies):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from .permanent_resolution_choices import controlled_creature_protection_result

        if (template != EXILE_PLAY_PROTECTION_TEMPLATE
                or not _is_simple_untargeted_program(program, event=LAND_PLAY_EVENT)
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or stable_json(program.event_condition) != stable_json(physical_card_play_event_condition(from_exile=True))
                or stable_json(program.effects) != stable_json((controlled_creature_protection_result("$source.zone_object"),))):
            raise EventSubscriptionError("Temporary protection requires a physical land or spell played from exile")
        return EXILE_PLAY_PROTECTION_DEPENDENCIES
    if template == OTHER_LAND_PLAY_SACRIFICE_TEMPLATE:
        from ..source_sacrifice_model import fixed_source_sacrifice_effect

        if (
            not _is_simple_untargeted_program(program, event=LAND_PLAY_EVENT, allow_limit=True)
            or stable_json(program.event_condition) != stable_json(other_land_play_condition())
            or stable_json(program.effects) != stable_json((fixed_source_sacrifice_effect(),))
        ):
            raise EventSubscriptionError("Other-land play requires the exact controller, different physical land, and source sacrifice")
        return (OTHER_LAND_PLAY_SACRIFICE_CAPABILITY, "trigger.event.normalized_public_action")
    if template not in {PHYSICAL_CARD_PLAY_TEMPLATE, PHYSICAL_EXILE_PLAY_TREASURE_TEMPLATE}:
        if _contains_physical_card_fact(program.event_condition):
            raise EventSubscriptionError("The physical-card fact requires the closed card-play production")
        return ()
    from_exile = template == PHYSICAL_EXILE_PLAY_TREASURE_TEMPLATE
    if (
        not _is_simple_untargeted_program(program, event=LAND_PLAY_EVENT, allow_limit=True)
        or stable_json(program.event_condition) != stable_json(physical_card_play_event_condition(from_exile=from_exile))
        or stable_json(program.effects) != stable_json((_physical_play_result(from_exile),))
    ):
        raise EventSubscriptionError("Card play requires both exact physical-card subscriptions and their fixed result")
    return ("trigger.event.normalized_public_action", "trigger.event.normalized_spell_cast",
            "trigger.subscription.fixed_multi_event", *(("token.creation.fixed_definition",) if from_exile else ()))


def _physical_play_result(from_exile: bool) -> dict[str, Any]:
    if not from_exile:
        return dict(_FIXED_CONTROLLER_DRAW)
    from ..fixed_token_production import predefined_token_identity
    from ..standard_token_abilities import TOKEN_ABILITY_PROFILE_FIELD

    name, characteristics = predefined_token_identity("Treasure", {
        "type_line": "Token Artifact — Treasure",
        "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
        TOKEN_ABILITY_PROFILE_FIELD: "tap_sac_any_color_mana_v1",
    })
    return {"op": "create_token", "controller": "$controller", "name": name,
            "quantity": 1, "characteristics": characteristics}


def _public_state_leaves(value: Any):
    yield from _iter_condition_nodes(value, field=FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD)


@dataclass(frozen=True, slots=True)
class FixedEventSubscription:
    event: str
    condition: FrozenMap | None = None

    def __post_init__(self) -> None:
        if type(self.event) is not str or not self.event:
            raise EventSubscriptionError(
                "Event subscription identities must be nonempty strings"
            )
        if self.condition is not None and isinstance(self.condition, Mapping):
            object.__setattr__(
                self,
                "condition",
                freeze_value(dict(self.condition), field="event condition"),
            )
        elif self.condition is not None:
            raise EventSubscriptionError(
                "Event subscription conditions must be immutable mappings"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event": self.event,
            "condition": (
                thaw_value(self.condition)
                if self.condition is not None
                else None
            ),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedEventSubscription":
        if set(value) != {"event", "condition"}:
            raise EventSubscriptionError(
                "Event subscription fields must be exactly event and condition"
            )
        condition = value["condition"]
        if condition is not None and not isinstance(condition, Mapping):
            raise EventSubscriptionError(
                "Event subscription condition must be an object or null"
            )
        return cls(
            event=str(value["event"] or ""),
            condition=condition,
        )


@dataclass(frozen=True, slots=True)
class FixedEventSubscriptionSet:
    subscriptions: tuple[FixedEventSubscription, ...]

    def __post_init__(self) -> None:
        if len(self.subscriptions) < 2:
            raise EventSubscriptionError(
                "Multi-event programs require at least two subscriptions"
            )
        events = [subscription.event for subscription in self.subscriptions]
        if len(events) != len(set(events)):
            raise EventSubscriptionError(
                "Multi-event subscriptions must have unique event identities"
            )

    def subscription_for(self, event: str) -> FixedEventSubscription | None:
        return next(
            (
                subscription
                for subscription in self.subscriptions
                if subscription.event == event
            ),
            None,
        )

    def with_shared_condition(self, condition: Mapping[str, Any]) -> FixedEventSubscriptionSet:
        """Conjoin one shared predicate with each event's occurrence filter."""
        return FixedEventSubscriptionSet(tuple(
            FixedEventSubscription(
                subscription.event,
                {"all": [subscription.condition, condition]}
                if subscription.condition is not None else condition,
            )
            for subscription in self.subscriptions
        ))

    def shared_public_state_condition(self) -> Mapping[str, Any] | None:
        """Recover the one intervening predicate shared by every subscription."""
        leaves = tuple(tuple(_public_state_leaves(sub.condition)) for sub in self.subscriptions)
        if not any(leaves):
            return None
        if any(len(conditions) != 1 for conditions in leaves):
            raise EventSubscriptionError("Each conditioned event requires one intervening predicate")
        shared = leaves[0][0]
        if not _is_truthy_public_state_leaf(shared):
            raise EventSubscriptionError("The shared intervening predicate is malformed")
        FixedPublicStateConditionSpec.from_dict(shared["condition"])
        for sub in self.subscriptions:
            condition = sub.condition
            if condition == shared:
                continue
            terms = condition["all"] if set(condition) == {"all"} else ()
            if (not isinstance(terms, tuple) or len(terms) != 2
                    or not isinstance(terms[0], Mapping) or terms[1] != shared):
                raise EventSubscriptionError("Conditioned events must conjoin the same intervening predicate")
        return shared

    def to_condition(self) -> dict[str, Any]:
        return {
            EVENT_SUBSCRIPTIONS_FIELD: [
                subscription.to_dict() for subscription in self.subscriptions
            ]
        }

    @classmethod
    def from_condition(
        cls,
        condition: Mapping[str, Any] | None,
    ) -> "FixedEventSubscriptionSet | None":
        if not isinstance(condition, Mapping):
            return None
        if EVENT_SUBSCRIPTIONS_FIELD not in condition:
            return None
        if set(condition) != {EVENT_SUBSCRIPTIONS_FIELD}:
            raise EventSubscriptionError(
                "Multi-event condition must contain only event_subscriptions"
            )
        raw = condition[EVENT_SUBSCRIPTIONS_FIELD]
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
            raise EventSubscriptionError(
                "event_subscriptions must be an array"
            )
        if any(not isinstance(value, Mapping) for value in raw):
            raise EventSubscriptionError(
                "event_subscriptions must contain objects"
            )
        return cls(
            tuple(FixedEventSubscription.from_dict(value) for value in raw)
        )


def fixed_event_subscription_condition(
    subscriptions: Sequence[FixedEventSubscription],
) -> dict[str, Any]:
    """Serialize one compiler-owned fixed subscription set."""

    return FixedEventSubscriptionSet(tuple(subscriptions)).to_condition()


def combat_participant_damage_condition() -> dict[str, Any]:
    return fixed_event_subscription_condition((
        FixedEventSubscription("creature.attacks"),
        FixedEventSubscription("creature.blocks"),
    ))


def graveyard_creature_transition_condition() -> dict[str, Any]:
    creature = {"field": "types", "op": "contains_any", "value": ["creature"]}
    return fixed_event_subscription_condition((
        FixedEventSubscription(GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, {"all": [
            {"field": "owner", "op": "eq", "value": "$source.controller"}, creature,
        ]}),
        FixedEventSubscription("creature.dies", {"field": "card", "op": "ne", "value": "$source.ref"}),
        FixedEventSubscription("card.enter_graveyard", {"all": [
            {"field": "from", "op": "ne", "value": "battlefield"}, creature,
        ]}),
    ))


def graveyard_creature_transition_damage_effect() -> dict[str, Any]:
    from ..fixed_damage_set_model import FixedDamageSetSpec, PlayerDamageGroup, PlayerDamageRelation

    group = FixedDamageSetSpec((PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),))
    return {"op": "damage_fixed_set", "source": "$source", "amount": 1, **group.to_dict()}


def creature_death_or_library_graveyard_condition() -> dict[str, Any]:
    return fixed_event_subscription_condition((
        FixedEventSubscription("creature.dies"),
        FixedEventSubscription("card.enter_graveyard", {"all": [
            {"field": "from", "op": "eq", "value": "library"},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
        ]}),
    ))


def creature_death_or_library_graveyard_loss_effect() -> dict[str, Any]:
    return {"op": "lose_life_each_opponent", "amount": 1}


def graveyard_creature_transition_runtime_dependencies(program, subscriptions) -> tuple[str, ...]:
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .grouped_graveyard_departure import (
        COVERAGE, DEPARTURE_DRAW_COVERAGE, DEPARTURE_DRAW_TEMPLATE,
        grouped_graveyard_departure_program_dependencies, own_turn_departure_draw_dependencies,
    )

    if (DEPARTURE_DRAW_COVERAGE in program.coverage
            or program.provenance.get("template_id") == DEPARTURE_DRAW_TEMPLATE):
        if subscriptions is not None:
            raise EventSubscriptionError("Own-turn graveyard departure draw requires one grouped subscription")
        return own_turn_departure_draw_dependencies(program, GRAVEYARD_DEPARTURE_LOOKBACK_EVENT)

    from .modal_selection import uses_distinct_turn_graveyard_modes

    if uses_distinct_turn_graveyard_modes(program.target_schema):
        from .modal_node_capabilities import modal_event_runtime_dependencies

        if subscriptions is not None:
            raise EventSubscriptionError("Graveyard departure modes require a single event subscription")
        return modal_event_runtime_dependencies(program)
    if COVERAGE in program.coverage:
        if subscriptions is not None:
            raise EventSubscriptionError("Grouped graveyard departure requires a single subscription")
        return grouped_graveyard_departure_program_dependencies(program, event=GRAVEYARD_DEPARTURE_LOOKBACK_EVENT)

    template = GRAVEYARD_CREATURE_TRANSITIONS_TEMPLATE.replace("fixed-counter-", "fixed-typed-effect-", 1)
    marked = template in str(program.provenance.get("template_id") or "").split("+")
    if not (marked or program.event == GRAVEYARD_DEPARTURE_LOOKBACK_EVENT or (
        subscriptions is not None and subscriptions.subscription_for(GRAVEYARD_DEPARTURE_LOOKBACK_EVENT) is not None
    )):
        return ()
    if (
        not _is_simple_untargeted_program(program, event=GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, allow_limit=True)
        or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed_multi_event_subscription"} <= set(program.coverage)
        or stable_json(program.event_condition) != stable_json(graveyard_creature_transition_condition())
        or stable_json(program.effects) != stable_json((graveyard_creature_transition_damage_effect(),))
    ):
        raise EventSubscriptionError("Graveyard creature transition damage requires all three exact current-source subscriptions")
    return _GRAVEYARD_CREATURE_TRANSITION_CAPABILITIES


def dungeon_completion_dependencies(program, subscriptions: FixedEventSubscriptionSet | None) -> tuple[str, ...]:
    if subscriptions is not None and subscriptions.subscription_for(DUNGEON_COMPLETED_EVENT) is not None:
        raise EventSubscriptionError("Dungeon completion requires a single event subscription")
    if program.event != DUNGEON_COMPLETED_EVENT:
        return ()
    player = {"battlefield": "$source.controller", "graveyard": "$source.owner"}.get(program.active_zone)
    if player is None or program.event_condition != {"field": "player", "op": "eq", "value": player}:
        raise EventSubscriptionError("Dungeon completion requires a source-relative completion subscription")
    return (DUNGEON_VENTURE_CAPABILITY,)


def event_has_capability_subscriber(host, event, capability):
    semantics = getattr(host, "semantics", None)
    return semantics is not None and any(
        capability in program.capability_dependencies for program in semantics.programs_for_event(event)
    )


def face_transition_event_dependencies(program, subscriptions):
    required = set()
    scopes = {
        FACE_DOWN_ENTRY_FIELD: ("permanent.enter", FACE_DOWN_ENTRY_CAPABILITY, True),
        TURN_FACE_UP_ACTOR_FIELD: (TURN_FACE_UP_EVENT, TURN_FACE_UP_ACTOR_CAPABILITY, "$source.controller"),
    }

    pairs = ((program.event, program.event_condition),) if subscriptions is None else (
        (child.event, child.condition) for child in subscriptions.subscriptions
    )
    for event, condition in pairs:
        for value in _iter_condition_nodes(condition):
            field = value.get("field")
            if isinstance(field, str) and field in scopes:
                expected_event, capability, expected_value = scopes[field]
                if (event != expected_event or program.active_zone != "battlefield"
                        or value != {"field": field, "op": "eq", "value": expected_value}
                        or type(value["value"]) is not type(expected_value)):
                    raise EventSubscriptionError("Face-transition facts require their closed battlefield subscription")
                required.add(capability)
    return tuple(sorted(required))


def _single_intervening_leaf(
    condition: Mapping[str, Any] | None,
    predicate,
    *,
    clause_error: str,
    leaf_error: str,
    spec_cls,
    occurrence_check=None,
    occurrence_error: str | None = None,
) -> Mapping[str, Any] | None:
    leaves = tuple(_public_state_leaves(condition))
    if not any(predicate(leaf.get("condition")) for leaf in leaves):
        return None
    clauses = condition["all"] if isinstance(condition, Mapping) and set(condition) == {"all"} else ()
    if (len(leaves) != 1 or not isinstance(clauses, (list, tuple)) or len(clauses) != 2
            or clauses[1] != leaves[0]):
        raise EventSubscriptionError(clause_error)
    leaf = leaves[0]
    if occurrence_error is None and occurrence_check is not None and not occurrence_check(clauses[0]):
        raise EventSubscriptionError(clause_error)
    if not _is_truthy_public_state_leaf(leaf):
        raise EventSubscriptionError(leaf_error)
    spec = spec_cls.from_dict(leaf["condition"])
    if occurrence_error is not None and not occurrence_check(clauses[0], spec):
        raise EventSubscriptionError(occurrence_error)
    return leaf


def _upkeep_hand_condition_leaf(condition: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    return _single_intervening_leaf(
        condition, is_upkeep_hand_condition,
        clause_error="Upkeep hand conditions require a closed upkeep participant",
        leaf_error="The upkeep intervening predicate is malformed",
        spec_cls=UpkeepParticipantHandCondition,
        occurrence_check=is_upkeep_participant_schedule,
    )


def commander_intervening_runtime_dependencies(program) -> tuple[str, ...]:
    from ..conditional_recipient_model import conditional_recipient_capabilities

    designation = "state_query.commander.designation"
    for leaf in _public_state_leaves(program.event_condition):
        condition = leaf.get("condition")
        if designation not in conditional_recipient_capabilities(condition):
            continue
        if (not _is_truthy_public_state_leaf(leaf)
                or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)):
            raise EventSubscriptionError("Commander conditions require the complete intervening predicate")
        FixedPublicStateConditionSpec.from_dict(condition)
        return ("trigger.condition.fixed_public_state", designation)
    return ()


def _intervening_leaf_runtime_dependencies(
    program, *, leaf_fn, expected_event: str, marker_present: bool, missing_leaf_error: str,
    required_coverage: set[str], shape_error: str, dependencies: tuple[str, ...],
) -> tuple[str, ...]:
    leaf = leaf_fn(program.event_condition)
    if leaf is None:
        if marker_present:
            raise EventSubscriptionError(missing_leaf_error)
        return ()
    if (program.event != expected_event or program.active_zone != "battlefield"
            or not required_coverage <= set(program.coverage)):
        raise EventSubscriptionError(shape_error)
    return dependencies


def upkeep_hand_runtime_dependencies(program) -> tuple[str, ...]:
    return _intervening_leaf_runtime_dependencies(
        program,
        leaf_fn=_upkeep_hand_condition_leaf,
        expected_event="step.begin",
        marker_present=UPKEEP_HAND_COUNT_CAPABILITY in program.capability_dependencies,
        missing_leaf_error="A declared upkeep hand condition requires its typed predicate",
        required_coverage={"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE},
        shape_error="Upkeep hand conditions require a battlefield intervening upkeep trigger",
        dependencies=("trigger.condition.fixed_public_state", SCHEDULED_PLAYER_CAPABILITY, UPKEEP_HAND_COUNT_CAPABILITY),
    )


def _greatest_artifact_upkeep_leaf(condition: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    leaves = tuple(_public_state_leaves(condition))
    if not any(isinstance(leaf.get("condition"), Mapping)
               and leaf["condition"].get("fact") == FixedPublicStateFact.CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT
               for leaf in leaves):
        return None
    from .cumulative_object_upkeep import CONTROLLER_UPKEEP

    expected = {
        "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
        "condition": greatest_artifact_mana_value_condition().to_dict(),
    }
    if (stable_json(condition) != stable_json({"all": [CONTROLLER_UPKEEP, expected]})
            or len(leaves) != 1 or leaves[0]["value"] is not True):
        raise EventSubscriptionError("Greatest artifact mana value requires its closed controller upkeep")
    return leaves[0]


def greatest_artifact_upkeep_runtime_dependencies(program) -> tuple[str, ...]:
    leaf = _greatest_artifact_upkeep_leaf(program.event_condition)
    if leaf is None:
        if GREATEST_ARTIFACT_MANA_VALUE_CAPABILITY in program.capability_dependencies:
            raise EventSubscriptionError("The greatest artifact capability requires its typed predicate")
        return ()
    if (not _is_simple_untargeted_program(program, event="step.begin")
            or program.destination is not None or program.requires_arbiter
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or stable_json(program.effects) != stable_json((_FIXED_CONTROLLER_DRAW,))):
        raise EventSubscriptionError("Greatest artifact upkeep requires one untargeted controller draw")
    return greatest_artifact_mana_value_condition_dependencies(leaf["condition"])


def _controller_keyword_absence_leaf(condition: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    return _single_intervening_leaf(
        condition, is_controller_creature_keyword_absence,
        clause_error="Controller creature keyword absence requires its controller end-step schedule",
        leaf_error="Controller creature keyword absence requires its closed intervening predicate",
        spec_cls=ControllerCreatureKeywordAbsence,
        occurrence_check=is_controller_end_step_schedule,
    )


def controller_keyword_absence_runtime_dependencies(program) -> tuple[str, ...]:
    return _intervening_leaf_runtime_dependencies(
        program,
        leaf_fn=_controller_keyword_absence_leaf,
        expected_event="step.begin",
        marker_present=CONTROLLER_CREATURE_KEYWORD_ABSENCE_COVERAGE in set(program.coverage),
        missing_leaf_error="Controller creature keyword absence coverage requires its typed predicate",
        required_coverage={CONTROLLER_CREATURE_KEYWORD_ABSENCE_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                           "intervening_condition"},
        shape_error="Controller creature keyword absence requires a battlefield intervening end-step trigger",
        dependencies=("trigger.condition.fixed_public_state",),
    )


def _controller_keyword_absence_holds(host, source, context, condition: ControllerCreatureKeywordAbsence) -> bool:
    from ..continuous_effect_model import Layer
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import object_matches_query

    controller = context.get("intervening_condition_controller", source.controller)
    if (type(controller) is not str or controller not in host.state.players
            or context.get("event") not in (None, "step.begin") or context.get("step") != "end_step"
            or context.get("player") != controller):
        raise GameRuleError("Controller creature keyword absence lost its original end-step controller")
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=(condition.keyword,))
    battlefield = host.state.players[controller].zones["battlefield"]
    return not any(
        object_matches_query(host._public_object_query_result(card, _maximum_layer=Layer.ABILITY), query)
        for object_id in battlefield
        if (card := host.state.cards[object_id]).controller == controller and not card.phased_out
    )


def _death_keyword_absence_leaf(condition: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    return _single_intervening_leaf(
        condition, is_death_keyword_absence,
        clause_error="Death keyword absence requires one closed occurrence and intervening predicate",
        leaf_error="Death keyword absence requires its explicit intervening predicate",
        spec_cls=DeathKeywordAbsence,
        occurrence_check=lambda clause, spec: (
            isinstance(clause, Mapping) and FrozenMap(clause) == FrozenMap(spec.occurrence_condition())
        ),
        occurrence_error="Death keyword absence requires another controlled creature of its subtype",
    )


def death_keyword_absence_runtime_dependencies(program) -> tuple[str, ...]:
    return _intervening_leaf_runtime_dependencies(
        program,
        leaf_fn=_death_keyword_absence_leaf,
        expected_event="creature.dies",
        marker_present=DEATH_KEYWORD_ABSENCE_COVERAGE in set(program.coverage),
        missing_leaf_error="Death keyword absence coverage requires its typed predicate",
        required_coverage={DEATH_KEYWORD_ABSENCE_COVERAGE, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
                           "intervening_condition"},
        shape_error="Death keyword absence requires a battlefield intervening creature-death trigger",
        dependencies=("trigger.condition.fixed_public_state", "trigger.event.normalized_zone_change"),
    )


OLDER_SOURCE_END_STEP_RETURN_CAPABILITY = "trigger.condition.older_source_controller_end_step_return"
ORIGINAL_SOURCE_ENTRY_TURN = "original_source_battlefield_entry_turn_v1"


def older_source_end_step_return_dependencies(program):
    leaves = tuple(_public_state_leaves(program.event_condition))
    kind = FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN
    older = tuple(leaf for leaf in leaves if isinstance(leaf.get("condition"), Mapping)
                  and leaf["condition"].get("kind") == kind)
    if not older and OLDER_SOURCE_END_STEP_RETURN_CAPABILITY not in program.capability_dependencies:
        return ()
    chain = program.event_condition.get("all", ()) if isinstance(program.event_condition, Mapping) else ()
    if (len(older) != 1 or len(leaves) != 1 or len(chain) != 2 or chain[1] != older[0]
            or not is_controller_end_step_schedule(chain[0])
            or not _is_simple_untargeted_program(program, event="step.begin")
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or tuple(program.effects) != ({"op": "bounce", "card": "$source.zone_object"},)):
        raise EventSubscriptionError("The older source return requires its closed controller end-step trigger")
    expected = {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
                "condition": FixedPublicStateConditionSpec(kind).to_dict()}
    if stable_json(older[0]) != stable_json(expected):
        raise EventSubscriptionError("The older source return changed its exact intervening condition")
    return ("trigger.condition.fixed_public_state", OLDER_SOURCE_END_STEP_RETURN_CAPABILITY,
            "permanent.return.owner_hand")


def public_state_intervening_actual(
    host,
    condition: Mapping[str, Any],
    *,
    source,
    context: Mapping[str, Any],
) -> bool:
    raw_condition = condition.get("condition")
    if not isinstance(raw_condition, Mapping):
        raise GameRuleError(
            "Public-state intervening conditions require a typed descriptor"
        )
    try:
        from .attached_greatest_power_condition import (
            AttachedGreatestPowerCondition, current_attached_greatest_power_holds, is_attached_greatest_power,
        )
        from .attached_attack_power_unblockable import (
            current_attached_power_at_most_holds, is_attached_power_at_most,
        )
        from .end_step_total_toughness import (
            current_total_toughness_holds, is_total_toughness_condition,
        )
        from .named_creature_entry_condition import (
            NamedCreatureEntryCondition, is_named_creature_entry_condition, named_creature_entry_holds,
        )

        if is_named_creature_entry_condition(raw_condition):
            return named_creature_entry_holds(
                host, NamedCreatureEntryCondition.from_dict(raw_condition), context,
                controller=source.controller, source_object_id=source.object_id,
            )
        if is_attached_greatest_power(raw_condition):
            AttachedGreatestPowerCondition.from_dict(raw_condition)
            return current_attached_greatest_power_holds(host, source)
        if is_attached_power_at_most(raw_condition):
            return current_attached_power_at_most_holds(host, source, raw_condition, context)
        if is_total_toughness_condition(raw_condition):
            return current_total_toughness_holds(host, source, raw_condition)
        if is_upkeep_hand_condition(raw_condition):
            hand_condition = UpkeepParticipantHandCondition.from_dict(raw_condition)
            return upkeep_hand_condition_holds(host.state, context, hand_condition)
        if is_controller_creature_keyword_absence(raw_condition):
            keyword_condition = ControllerCreatureKeywordAbsence.from_dict(raw_condition)
            return _controller_keyword_absence_holds(host, source, context, keyword_condition)
        if is_death_keyword_absence(raw_condition):
            death_condition = DeathKeywordAbsence.from_dict(raw_condition)
            return death_condition.holds(context, controller=context.get("intervening_condition_controller", source.controller))
        from .end_step_damaged_opponent_counter import (
            is_damaged_opponent_condition,
            source_dealt_damage_to_opponent_this_turn,
        )
        if is_damaged_opponent_condition(raw_condition):
            return source_dealt_damage_to_opponent_this_turn(host, source, raw_condition)
        public_condition = FixedPublicStateConditionSpec.from_dict(raw_condition)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    controller = context.get("intervening_condition_controller")
    if controller is not None and (
        type(controller) is not str or controller not in host.state.players
    ):
        raise GameRuleError(
            "Intervening-condition controller must name an active seat"
        )
    public_source = copy.copy(source)
    if isinstance(controller, str):
        public_source.controller = controller
    locked_identity = context.get("source_logical_object_id")
    if public_condition.kind is FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN and controller is not None:
        entry_turn = context.get(ORIGINAL_SOURCE_ENTRY_TURN)
        if (type(entry_turn) is not int or entry_turn < 0 or type(locked_identity) is not str or not locked_identity
                or (public_source.logical_object_id == locked_identity
                    and public_source.entered_battlefield_turn_sequence != entry_turn)):
            raise GameRuleError("The intervening return lost its original source entry history")
        public_source.entered_battlefield_turn_sequence = entry_turn
    if (
        isinstance(controller, str)
        and type(locked_identity) is str
        and locked_identity
        and public_source.logical_object_id != locked_identity
    ):
        public_source.zone = "departed"
        public_source.attached_to = None
        public_source.counters = {}
        identity_prefix = f"{public_source.object_id}@"
        incarnation = locked_identity.removeprefix(identity_prefix)
        if (
            not locked_identity.startswith(identity_prefix)
            or not incarnation.isdigit()
        ):
            raise GameRuleError(
                "Intervening-condition source identity is malformed"
            )
        public_source.zone_change_counter = int(incarnation)
    return host._fixed_public_state_condition_holds(
        public_source,
        public_condition,
    )


def combat_draw_count_intervening_recheck(host, program, *, context, controller):
    """Recheck a controller draw threshold independently of its source and original turn seat."""
    if program.event != "step.begin" or FIXED_PUBLIC_STATE_INTERVENING_COVERAGE not in program.coverage:
        return None
    condition = program.event_condition
    if not isinstance(condition, Mapping):
        return None
    atoms = condition.get("all")
    if not isinstance(atoms, (list, tuple)) or len(atoms) != 2:
        return None
    occurrence, descriptor = atoms
    if not isinstance(occurrence, Mapping) or FrozenMap(occurrence) != FrozenMap({"all": [
        {"field": "player", "op": "eq", "value": "$source.controller"},
        {"field": "step", "op": "eq", "value": "beginning_combat"},
    ]}):
        return None
    if not isinstance(descriptor, Mapping) or descriptor.get("field") != FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD:
        return None
    raw = descriptor.get("condition")
    if not isinstance(raw, Mapping) or raw.get("kind") != FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST.value:
        return None
    original_controller = context.get("intervening_condition_controller")
    if (type(controller) is not str or type(original_controller) is not str
            or controller not in host.state.players or original_controller not in host.state.players
            or context.get("event") != "step.begin" or context.get("step") != "beginning_combat"
            or context.get("player") != original_controller
            or (controller != original_controller and type(context.get("copied_from_stack")) is not str)):
        raise GameRuleError("Combat draw threshold lost its occurrence or trigger controller")
    from ..drawing.restrictions import drawn_this_turn

    try:
        threshold = FixedPublicStateConditionSpec.from_dict(raw)
        return drawn_this_turn(host, controller) >= threshold.amount
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def intervening_recheck_condition(program, *, context, controller):
    """Select the intervening predicate without reapplying its occurrence filter."""
    condition = program.event_condition
    upkeep = UPKEEP_HAND_COUNT_CAPABILITY in program.capability_dependencies
    keyword_absence = CONTROLLER_CREATURE_KEYWORD_ABSENCE_COVERAGE in program.coverage
    death_absence = DEATH_KEYWORD_ABSENCE_COVERAGE in program.coverage
    if not (upkeep or keyword_absence or death_absence) and (
        FIXED_PUBLIC_STATE_INTERVENING_COVERAGE not in program.coverage or EVENT_SUBSCRIPTIONS_FIELD not in condition
    ):
        return condition
    try:
        if upkeep:
            shared = _upkeep_hand_condition_leaf(condition)
            events = (program.event,)
        elif keyword_absence:
            shared = _controller_keyword_absence_leaf(condition)
            events = (program.event,)
        elif death_absence:
            shared = _death_keyword_absence_leaf(condition)
            events = (program.event,)
        else:
            subscriptions = FixedEventSubscriptionSet.from_condition(condition)
            assert subscriptions is not None
            shared = subscriptions.shared_public_state_condition()
            events = tuple(sub.event.removesuffix('.self') for sub in subscriptions.subscriptions)
        if (shared is None or type(controller) is not str
                or context.get('intervening_condition_controller') != controller
                or context.get('event') not in events):
            raise EventSubscriptionError('Conditioned trigger lost its occurrence or locked controller')
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return shared


def _validate_land_entry_context(players, context, error_message: str) -> tuple[str, str]:
    player = context.get("controller")
    identity = context.get("card_object_identity")
    types = context.get("types")
    if (type(player) is not str or player not in players or type(identity) is not str or not identity
            or not isinstance(types, (tuple, list)) or "land" not in types):
        raise ValueError(error_message)
    return player, identity


def other_land_arrival_holds(state, context):
    from ..public_history_query_model import PublicHistoryQuerySpec, matching_public_history_events

    player, identity = _validate_land_entry_context(
        state.players, context, "Another-land history requires the exact committed land entry",
    )
    entries = matching_public_history_events(state, player, PublicHistoryQuerySpec("permanent_entered", types_all=("land",)))
    if entries is None:
        return False
    identities = {row.object_incarnation for row in entries if row.object_incarnation}
    return identity in identities and len(identities) > 1


def entrant_land_advantage_holds(host, context, *, trigger_controller):
    """Compare the committed entering seat and the original trigger controller."""
    from ..continuous_effect_model import Layer
    from ..player_maximum import current_player_metric_values
    from ..player_maximum_model import LAND_COUNT_METRIC

    if type(trigger_controller) is not str or trigger_controller not in host.state.players:
        raise ValueError("Land advantage requires the original normalized land entrant and trigger controller")
    entrant, _identity = _validate_land_entry_context(
        host.state.players, context,
        "Land advantage requires the original normalized land entrant and trigger controller",
    )
    if entrant == trigger_controller:
        return False
    values = dict(current_player_metric_values(
        host.state, LAND_COUNT_METRIC,
        public_object_resolver=lambda card: host._public_object_query_result(card, _maximum_layer=Layer.COLOR),
    ))
    return entrant in values and trigger_controller in values and values[entrant] > values[trigger_controller]


def entrant_land_advantage_runtime_dependencies(program):
    """Require the original intervening event, one exact private result and its recheck."""
    from ..land_entry_condition_model import (
        ENTRANT_LAND_ADVANTAGE_CAPABILITY, ENTRANT_LAND_ADVANTAGE_COVERAGE,
        entrant_land_advantage_condition, entrant_land_advantage_leaf_is_closed, uses_entrant_land_advantage,
    )
    from ..object_predicate import ObjectQuerySpec

    original = uses_entrant_land_advantage(program.event_condition)
    if (not original and ENTRANT_LAND_ADVANTAGE_CAPABILITY not in program.capability_dependencies
            and ENTRANT_LAND_ADVANTAGE_COVERAGE not in program.coverage):
        return ()
    expected = {"op": "put_card_from_hand", "player": "$controller", "tapped": False,
                "query": ObjectQuerySpec(zones=("hand",), types_all=("land",)).canonical_dict()}
    condition = FrozenMap(program.event_condition or {})
    if (not _is_simple_untargeted_program(program, event="land.enter", allow_limit=True)
            or condition != FrozenMap(entrant_land_advantage_condition())
            or not entrant_land_advantage_leaf_is_closed(condition["all"][1])
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(expected)
            or program.effects[0]["tapped"] is not False
            or not {"intervening_condition", ENTRANT_LAND_ADVANTAGE_COVERAGE} <= set(program.coverage)):
        raise ValueError("Land advantage requires the closed opponent land trigger and its private land entry")
    return (ENTRANT_LAND_ADVANTAGE_CAPABILITY, "trigger.condition.fixed_public_state",
            "trigger.effect.fixed_event", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "zone.change.destination_replacement", "zone.move.fixed_private_hand_choice")


def _recheck_greatest_artifact_upkeep(host, program, context, controller) -> bool:
    from ..public_characteristic_aggregates import current_greatest_artifact_mana_value_control

    greatest_artifact_upkeep_runtime_dependencies(program)
    observer = context.get("intervening_condition_controller")
    copy_from = context.get("copied_from_stack")
    if (context.get("event") != "step.begin" or context.get("step") != "upkeep"
            or type(observer) is not str or observer not in host.state.players or context.get("player") != observer
            or type(controller) is not str or controller not in host.state.players
            or ("copied_from_stack" in context and (type(copy_from) is not str or not copy_from))
            or (copy_from is None and controller != observer)):
        raise EventSubscriptionError("Greatest artifact recheck lost its original upkeep or resolving controller")
    # Occurrence facts stay sealed to the original upkeep, including for copies.
    # 'You' in the resolving condition belongs to the controller of this stack item.
    return current_greatest_artifact_mana_value_control(
        host.state, controller, host._public_object_query_result,
    ) is True


def _land_entry_intervening_recheck(host, program, context, controller):
    from ..land_entry_condition_model import (
        ENTRANT_LAND_ADVANTAGE_COVERAGE, OTHER_LAND_ARRIVAL_COVERAGE, OTHER_LAND_ARRIVAL_EVENT,
    )

    if ENTRANT_LAND_ADVANTAGE_COVERAGE in program.coverage:
        if context.get("event") != OTHER_LAND_ARRIVAL_EVENT:
            raise ValueError("The land advantage recheck lost its normalized event")
        return entrant_land_advantage_holds(host, context, trigger_controller=controller)
    if OTHER_LAND_ARRIVAL_COVERAGE in program.coverage:
        if context.get("event") != OTHER_LAND_ARRIVAL_EVENT:
            raise ValueError("The land entry history recheck lost its normalized event")
        return other_land_arrival_holds(host.state, context)
    return None


def _recheck_priority_event_conditions(host, program, *, context, controller, source_object_id):
    from .spell_cast_events import (
        OFF_TURN_CAST_DAMAGE_CAPABILITY, OFF_TURN_CAST_DRAW_FIELD, OFF_TURN_OPPONENT_TOKEN_CAPABILITY,
        recheck_off_turn_cast_damage,
    )

    try:
        from .monarch_conditions import recheck as recheck_monarch

        monarch = recheck_monarch(host, program, context, controller)
        if monarch is not None:
            return monarch
        from ..source_damage_death import OPPOSING_DEATH_DRAW_COVERAGE, recheck_opposing_death_draw

        if OPPOSING_DEATH_DRAW_COVERAGE in program.coverage:
            return recheck_opposing_death_draw(host, program, context, source_object_id)
        if "off_turn_destroy" in program.coverage:
            from ..event_counter_reference import EVENT_COUNTER_CONTEXT, event_object_identity
            from ..triggered_mana_model import LAND_MANA_TAP_EVENT
            from .land_mana_tap_triggers import land_tap_off_turn, runtime_dependencies

            # CR 603.4 checks the original activating player again, independently
            # of the enchantment's current zone or the land's current controller.
            player = context.get("player")
            if (not runtime_dependencies(program) or context.get("event") != LAND_MANA_TAP_EVENT
                    or type(player) is not str or player not in host.state.players
                    or context.get("land_tap_off_turn") is not True
                    or context.get(EVENT_COUNTER_CONTEXT) != event_object_identity(LAND_MANA_TAP_EVENT, context)):
                raise ValueError("Off-turn land destruction lost its activating player or land incarnation")
            return land_tap_off_turn(host.state, player)
        if ({OFF_TURN_CAST_DAMAGE_CAPABILITY, OFF_TURN_OPPONENT_TOKEN_CAPABILITY}.intersection(program.capability_dependencies)
                or any(OFF_TURN_CAST_DRAW_FIELD in effect for effect in program.effects)):
            return recheck_off_turn_cast_damage(host.state, context)
        from ..extra_combat_model import EQUIPPED_FIRST_COMBAT_CAPABILITIES
        from .attack_batches import recheck_equipped_first_combat_phase

        if EQUIPPED_FIRST_COMBAT_CAPABILITIES.intersection(program.capability_dependencies):
            return recheck_equipped_first_combat_phase(host, program, context)
        from .unpaid_creature_entry import GRAVEYARD_COPY_CAPABILITY, graveyard_copy_members

        if GRAVEYARD_COPY_CAPABILITY in program.capability_dependencies:
            return bool(graveyard_copy_members(context, controller=controller, excluded_id=source_object_id))
        from ..library_search_model import REPEAT_PLAINS_SEARCH_CAPABILITY
        from .library_search_rules import recheck_repeat_plains_search_entry

        if REPEAT_PLAINS_SEARCH_CAPABILITY in program.capability_dependencies:
            return recheck_repeat_plains_search_entry(host, program, context, controller)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    return None


def source_event_intervening_recheck(host, program, *, context, controller, source_object_id):
    """Recheck a condition whose source occurrence carries the relevant facts."""
    from .suspended_time_triggers import COVERAGE as SUSPENDED_TIME, intervening_holds

    if SUSPENDED_TIME in program.coverage:
        return intervening_holds(host, program, context=context, controller=controller,
                                 source_object_id=source_object_id)
    from .eminence_event_sources import CAPABILITY as DUAL_ZONE_EVENT, recheck as recheck_source
    from .turned_face_up_fight import COVERAGE as TURN_UP_FIGHT, still_a_creature

    if DUAL_ZONE_EVENT in program.capability_dependencies:
        return recheck_source(host, program, context=context, controller=controller, source_object_id=source_object_id)

    if TURN_UP_FIGHT in program.coverage:
        return still_a_creature(host, context)
    priority = _recheck_priority_event_conditions(
        host, program, context=context, controller=controller, source_object_id=source_object_id,
    )
    if priority is not None:
        return priority
    from ..other_spell_history_model import OTHER_SPELL_CAST_MECHANIC
    from .attached_greatest_power_condition import attached_greatest_power_event_condition, recheck_attached_greatest_power
    from .combat_damage_entry_history import COMBAT_DAMAGE_ENTRY_COVERAGE, recheck_combat_damage_entry
    from .entrant_name_absence import ENTRANT_NAME_ABSENCE_COVERAGE, recheck_entrant_name_absence
    from .defended_attack_draw import DEFENDED_ATTACK_DRAW_COVERAGE, recheck_defended_attack_draw
    from .other_spell_history_shapes import recheck_other_spell_self_cast
    from .trigger_source_information import original_source_tap_expectation, recheck_original_source_tap

    from .departure_counter_transfer import (
        DEPARTURE_COUNTER_TRANSFER_COVERAGE, departure_counter_condition_holds,
    )

    from .opponent_off_turn_draw import OFF_TURN_DRAW_CAPABILITY, off_turn_draw_holds
    from .cast_hand_refill import CAPABILITY as CAST_HAND_REFILL, recheck_refill
    from .death_battlefield_return import COUNTERLESS_DEATH_RETURN_CAPABILITY, counterless_death_return_holds

    from .opposing_end_step_advantage import OCCURRENCE_COVERAGE, recheck_opposing_end_step_advantage
    from .upkeep_other_subtype import COVERAGE as UPKEEP_SUBTYPE_COVERAGE, recheck as recheck_upkeep_subtype
    from .opposing_owner_entry_life import OPPOSING_GRAVEYARD_LIFE_CAPABILITY, recheck_graveyard_quest_condition
    from .upkeep_game_win import SOURCE_COUNTER_UPKEEP_WIN_COVERAGE, recheck_source_counter_upkeep_win
    from .linked_exile_return_shapes import COUNTER_END_STEP_BLINK_CAPABILITY, recheck_counter_end_step_blink

    from .spell_cast_events import SOURCE_KICKED_CAST_CAPABILITY, recheck_source_kicked_cast
    from .paired_kicker_triggers import CAPABILITY as SOURCE_PAIRED_KICKER, recheck_source_paired_kicker
    try:
        from .treasure_paid_cast import CAPABILITY as TREASURE_PAID_CAST_CAPABILITY, recheck_treasure_paid_cast

        if TREASURE_PAID_CAST_CAPABILITY in program.capability_dependencies and program.event == "spell.cast":
            return recheck_treasure_paid_cast(program, context, controller)
        if COUNTER_END_STEP_BLINK_CAPABILITY in program.capability_dependencies:
            return recheck_counter_end_step_blink(host.state.cards, context,
                                                  controller=controller, source_object_id=source_object_id)
        if SOURCE_KICKED_CAST_CAPABILITY in program.capability_dependencies:
            return recheck_source_kicked_cast(
                host, program, context, controller=controller, source_object_id=source_object_id,
            )
        if SOURCE_PAIRED_KICKER in program.capability_dependencies:
            return recheck_source_paired_kicker(
                host, program, context, controller=controller, source_object_id=source_object_id,
            )
        if SOURCE_COUNTER_UPKEEP_WIN_COVERAGE in program.coverage:
            return recheck_source_counter_upkeep_win(host, program, context, controller, source_object_id)
        if OPPOSING_GRAVEYARD_LIFE_CAPABILITY in program.capability_dependencies:
            return recheck_graveyard_quest_condition(host.state, context, source_object_id=source_object_id)
        if CAST_HAND_REFILL in program.capability_dependencies:
            return recheck_refill(host, program, context, controller, source_object_id)
        if GREATEST_ARTIFACT_MANA_VALUE_CAPABILITY in program.capability_dependencies:
            return _recheck_greatest_artifact_upkeep(host, program, context, controller)
        if OFF_TURN_DRAW_CAPABILITY in program.capability_dependencies:
            if context.get("event") != "card.drawn":
                raise ValueError("An off-turn draw recheck lost its committed occurrence")
            return off_turn_draw_holds(host.state, context)
        from .loyalty_permission_programs import LOYALTY_ABSENCE_MECHANIC, recheck_loyalty_absence

        if LOYALTY_ABSENCE_MECHANIC in program.coverage:
            return recheck_loyalty_absence(host, program, context, controller)
        if UPKEEP_SUBTYPE_COVERAGE in program.coverage:
            return recheck_upkeep_subtype(host, program, context, controller)
        if OCCURRENCE_COVERAGE.intersection(program.coverage):
            return recheck_opposing_end_step_advantage(host, program, context, controller)
        if DEPARTURE_COUNTER_TRANSFER_COVERAGE in program.coverage:
            return departure_counter_condition_holds(context, controller)
        if COUNTERLESS_DEATH_RETURN_CAPABILITY in program.capability_dependencies:
            return counterless_death_return_holds(context)
        from ..extra_combat_model import MAIN_PHASE_EXTRA_COMBAT_MECHANIC, own_main_phase_for_combat
        from .effect_node_capabilities import main_phase_extra_combat_program_dependencies

        from .monarch_capability_shapes import OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY, recheck_opponent_monarch_upkeep

        from .monarch_capability_shapes import (
            controller_monarch_upkeep_dependencies, recheck_controller_monarch_upkeep,
        )
        if controller_monarch_upkeep_dependencies(program):
            return recheck_controller_monarch_upkeep(host, program, context, controller)
        if OPPONENT_MONARCH_UPKEEP_TOKEN_CAPABILITY in program.capability_dependencies:
            return recheck_opponent_monarch_upkeep(host, program, context, controller)
        from .monarch_combat_hand_tax import recheck_monarch_combat_hand_tax

        hand_tax = recheck_monarch_combat_hand_tax(host, program, context, controller)
        if hand_tax is not None:
            return hand_tax
        from .main_phase_combat_model import ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY

        if ENTRY_NEXT_ATTACK_UNTAP_CAPABILITY in program.capability_dependencies:
            from .main_phase_combat_runtime import recheck_entry_main_phase_combat

            return recheck_entry_main_phase_combat(host, program, context, controller, source_object_id)
        if MAIN_PHASE_EXTRA_COMBAT_MECHANIC in program.coverage:
            if context.get("event") != "land.enter" or not main_phase_extra_combat_program_dependencies(program):
                raise ValueError("Main-phase combat recheck lost its original landfall trigger")
            return own_main_phase_for_combat(host.state, controller)
        land_entry = _land_entry_intervening_recheck(host, program, context, controller)
        if land_entry is not None:
            return land_entry
        from .second_main_tapped_hand_entry import CAPABILITY as SURVIVAL_HAND_ENTRY

        expected_tapped = original_source_tap_expectation(host.state, program)
        if expected_tapped is not None:
            return recheck_original_source_tap(
                host, context, event=program.event, controller=controller, source_object_id=source_object_id,
                expected_tapped=expected_tapped,
                step="main" if SURVIVAL_HAND_ENTRY in program.capability_dependencies else "draw",
            )
        if COMBAT_DAMAGE_ENTRY_COVERAGE in program.coverage:
            return recheck_combat_damage_entry(host.state, context)
        if ENTRANT_NAME_ABSENCE_COVERAGE in program.coverage:
            return recheck_entrant_name_absence(host, context, controller)
        if DEFENDED_ATTACK_DRAW_COVERAGE in program.coverage:
            return recheck_defended_attack_draw(host, program, context, controller)
        if OTHER_SPELL_CAST_MECHANIC in program.coverage:
            return recheck_other_spell_self_cast(
                host.state, context, controller=controller, source_object_id=source_object_id,
            )
        from .named_creature_entry_condition import named_creature_entry_condition, named_creature_entry_holds

        named_creature = named_creature_entry_condition(program.event_condition)
        if named_creature is not None:
            if context.get("event") != "permanent.enter":
                raise ValueError("Named-creature entry lost its original occurrence")
            return named_creature_entry_holds(
                host, named_creature, context, controller=controller, source_object_id=source_object_id,
            )
        if attached_greatest_power_event_condition(program.event_condition) is not None:
            return recheck_attached_greatest_power(
                host, context, controller=controller, source_object_id=source_object_id,
            )
        from .paid_noncreature_counter_transform import paid_cast_transform_runtime_dependencies, recheck_committed_payment
        from .increment_condition import recheck_paid_cast_power
        from .spell_cast_events import shortfall_dependencies, bind_current_shortfall

        if program.event == "spell.cast" and shortfall_dependencies(program):
            return bind_current_shortfall(host, context, controller)
        power_comparison = recheck_paid_cast_power(host, program, context, source_object_id=source_object_id)
        if power_comparison is not None:
            return power_comparison
        if paid_cast_transform_runtime_dependencies(program):
            return recheck_committed_payment(context)
        from .event_outcome_shapes import uses_zero_mana_cast_condition, zero_mana_cast_result_recheck

        if uses_zero_mana_cast_condition(program.event_condition):
            return zero_mana_cast_result_recheck(program, context)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc

    return _recheck_attack_or_entry_occurrence(host, program, context=context, controller=controller, source_object_id=source_object_id)


def _recheck_attack_or_entry_occurrence(host, program, *, context, controller, source_object_id):
    from ..attack_batch_model import DECLARED_ATTACK_POWER_COVERAGE
    from .attacked_player_life import (
        ATTACKED_PLAYER_LIFE_COVERAGE, GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE, MOST_LIFE_ATTACK_COVERAGE,
        attacked_player_life_holds, grouped_opponent_attack_life_holds,
        grouped_opponent_attack_life_program_dependencies, source_attacks_player_with_most_life,
    )
    from .nonhand_cast_entry_haste import COVERAGE as ENTRY_HASTE_COVERAGE, recheck_original_entry_haste

    if ENTRY_HASTE_COVERAGE in program.coverage:
        try:
            return recheck_original_entry_haste(host, program, context)
        except (KeyError, TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if (isinstance(program.event_condition, Mapping)
            and program.event_condition.get("field") == "other_creatures_on_battlefield_at_least"):
        return other_creatures_on_battlefield_at_least_holds(host, program.event_condition, context, controller=controller)
    try:
        from .attack_batches import SOLE_PLAYER_ATTACK_FIELD, sole_player_attack_recheck

        if (isinstance(program.event_condition, Mapping)
                and program.event_condition.get("field") == SOLE_PLAYER_ATTACK_FIELD):
            return sole_player_attack_recheck(host, context)
        if DECLARED_ATTACK_POWER_COVERAGE in program.coverage:
            from .attack_batches import declared_attack_power_recheck
            return declared_attack_power_recheck(program, context, controller=controller, source_object_id=source_object_id)
        if GROUPED_OPPONENT_ATTACK_LIFE_COVERAGE in program.coverage:
            grouped_opponent_attack_life_program_dependencies(program)
            if context.get("event") != program.event:
                raise ValueError("Grouped attack life lost its original event")
            return grouped_opponent_attack_life_holds(host, context, controller)
        from .attacker_mana_payment import DEFENDED_ATTACK_COVERAGE, defended_attack_recheck

        if DEFENDED_ATTACK_COVERAGE in program.coverage:
            return defended_attack_recheck(context, controller)
        if MOST_LIFE_ATTACK_COVERAGE in program.coverage:
            return source_attacks_player_with_most_life(host, context, source_object_id=source_object_id)
        if ATTACKED_PLAYER_LIFE_COVERAGE in program.coverage:
            return attacked_player_life_holds(host, context, source_object_id=source_object_id, controller=controller)
        if 'ravenous_entry_x' in program.coverage:
            from ..ravenous_model import EntryXInformation, ENTRY_X_FIELD, validate_ravenous_condition
            validate_ravenous_condition(program.event_condition)
            info = EntryXInformation.from_dict(context.get(ENTRY_X_FIELD))
            if info.object_id != source_object_id or info.logical_object_id != context.get('source_logical_object_id'):
                raise ValueError('Ravenous recheck changed its original entry identity')
            return info.amount >= 5
        if "cast_from_nonhand_entry_intervening" in program.coverage:
            from .entry_cast_information import nonhand_entrant_was_cast_by
            return nonhand_entrant_was_cast_by(host, context, controller=controller)
        if 'source_entry_cast_intervening' in program.coverage:
            from .entry_cast_information import source_entry_cast_value
            from ..source_entry_cast_information import validate_source_entry_cast_condition
            from ..continuous_effect_model import ContinuousObjectIdentity
            validate_source_entry_cast_condition(program.event_condition)
            return source_entry_cast_value(host, context, controller=controller,
                source=ContinuousObjectIdentity(source_object_id, context.get('source_logical_object_id')),
                spent_color=program.event_condition.get("spent_color"),
                paid_treasure=program.event_condition.get("paid_treasure") is True,
                minimum_other_creatures=program.event_condition.get("minimum_other_creatures"),
                graveyard_subtype_minimum=program.event_condition.get("graveyard_subtype_minimum"),
                origin=program.event_condition.get('origin'), any_caster=program.event_condition.get('caster')=='any')
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    return None


def other_creatures_on_battlefield_at_least_holds(host, condition, context, *, controller):
    from ..object_query import query_objects
    from .qualified_destruction import OTHER_CREATURES_SET

    if (not isinstance(condition, Mapping)
            or set(condition) != {"field", "op", "value", "minimum"}
            or condition["field"] != "other_creatures_on_battlefield_at_least"
            or condition["op"] != "eq" or condition["value"] is not True
            or type(condition["minimum"]) is not int or condition["minimum"] < 1):
        raise GameRuleError("Other-creatures entry condition requires a positive integer minimum")
    entrant_id = context.get("card_object_identity") or context.get("logical_object_id")
    if type(entrant_id) is not str or not entrant_id:
        raise GameRuleError("Other-creatures entry condition lost the entering creature identity")
    rows = query_objects(host.affected_permanent_object_rows(controller), OTHER_CREATURES_SET.query)
    return sum(row.logical_object_id != entrant_id for row in rows) >= condition["minimum"]


__all__ = [
    "EVENT_SUBSCRIPTIONS_FIELD",
    "EventSubscriptionError",
    "FixedEventSubscription",
    "FixedEventSubscriptionSet",
    "fixed_event_subscription_condition",
    "intervening_recheck_condition",
    "public_state_intervening_actual",
    "upkeep_hand_runtime_dependencies",
    "controller_keyword_absence_runtime_dependencies",
    "death_keyword_absence_runtime_dependencies",
    "source_event_intervening_recheck",
]


def publish_clash_win(host, result):
    """Consume only the just-committed outcome inside the resolver transaction."""
    from ..errors import GameRuleError
    from ..semantic_choices.clash import validate_clash_events
    from .clash import ClashOutcome

    events = host.state.events
    if type(result) is not ClashOutcome or not events or events[-1].code != "clash.result":
        raise GameRuleError("A clash must be committed exactly once before win discovery")
    event = events[-1]
    result.validate()
    validate_clash_events(events[-2:] if result.revealed else events[-1:])
    if (event.actor != result.actor or event.event_id != host.state.event_sequence
            or result != ClashOutcome.restore(event.to_dict()["details"]["replay"])):
        raise GameRuleError("The committed clash does not match this round")
    winner = result.winner
    if winner is None:
        return
    # The receipt precedes discovery so even a reentrant callback cannot publish twice.
    # Dispatch discovers current fragments and queues triggers for normal APNAP placement.
    context = {"player": winner, "clash_event_id": event.event_id}
    if any(row.get("kind") == "clash.win_discovery" and row.get("clash_event_id") == event.event_id
           for row in host.state.annotations):
        raise GameRuleError("A clash win cannot be delivered twice")
    host.state.annotations.append({"kind": "clash.win_discovery", **context})
    host._dispatch_semantic_event("clash.won", context)
