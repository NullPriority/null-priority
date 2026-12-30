from __future__ import annotations
from .token_creation_event_bindings import TOKEN_CREATION_VARIANTS
from .crime_bindings import CRIME_VARIANTS
from ..crime_model import crime_fact_dependencies
from ..rules.source_subtype_progression import ring_damage_trigger_node_dependencies

from dataclasses import dataclass, replace
from enum import Enum
from .trigger_event_vocabulary import FixedCounterTriggerEvent
from . import regex_working_set as re
from typing import Any, Callable, Mapping, Sequence

from ..entry_designations import LINKED_PLAYER_CAST_MILL_TEMPLATE, LINKED_PLAYER_RECEIVED_DAMAGE_TEMPLATE
from ..rules.event_subscriptions import (
    CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_TEMPLATE, FixedEventSubscriptionSet,
    GRAVEYARD_CREATURE_TRANSITIONS_TEMPLATE, OWNED_ZONE_EXILE_VARIANT,
)
from ..power_sacrifice_model import (
    ATTACK_SACRIFICE_STAT_TEMPLATE, CONTROLLER_SACRIFICE_LIFE_TEMPLATE, ENTRY_SACRIFICE_POWER_DRAW_TEMPLATE,
)
from ..attack_batch_model import DECLARED_ATTACK_POWER_CAPABILITY, declared_attack_power_condition
from ..rules.source_references import SourceReferenceSpec
from .source_self_effect_templates import normalized_source_event_line
from .counter_zone_trigger_templates import _zone_change_trigger_binding
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD
from ..rules.capabilities import CapabilityRegistry
from ..rules.scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE, SCHEDULED_PLAYER_MECHANIC
from .announced_damage_templates import fixed_announced_damage_template
from .dependency_gate import dependency_gate
from .modal_templates import FIXED_NONREPEATING_MODAL_MECHANIC
from . import trigger_result_templates
from .trigger_result_templates import accepts_counter_binding_result
from .trigger_source_event_results import (
    _extended_binding_effect_template,
    _extended_self_entry_node,
    _extended_trigger_closure,
)
from .fixed_public_event_trigger_bindings import source_damage_incarnation_condition, validate_public_trigger_metadata
from .ir_model import OracleNode, OracleResidual, SourceSpan
from .trigger_runtime_coverage import fixed_typed_result_requires_current_ability
from .spell_cast_predicates import (
    FixedSpellCastCharacteristicKind,
    FixedSpellCastCharacteristicQuery,
    FixedSpellCastCharacteristicTerm,
    FixedSpellCastController,
    FixedSpellCastOrigin,
    FixedSpellCastQuality,
    FixedSpellCastSubject,
    FixedSpellCastTurnRelation,
    fixed_spell_cast_binding_spec,
)
from .public_trigger_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY, PUBLIC_INTERVENING_IF_TRIGGER, PublicTriggerCondition,
    bind_public_intervening_trigger, public_trigger_condition_capabilities,
    public_state_source_self_trigger_spec,
)
from .qualified_zone_event_bindings import QUALIFIED_ZONE_VARIANT, qualified_public_zone_event_binding_spec, public_binding_from_spec
from .aggregated_zone_event_bindings import AGGREGATED_ZONE_VARIANT, aggregated_public_zone_event_binding_spec
from .counter_placement_event_bindings import COUNTER_EVENT_VARIANTS
from .fixed_public_action_event_bindings import QUALIFIED_DAMAGE_BATCH_VARIANT, QUALIFIED_DAMAGE_SINGULAR_VARIANT
from .tap_state_event_bindings import (
    TAP_STATE_EVENT_VARIANT, TAP_STATE_EVENT_VARIANTS,
    public_trigger_binding_spec, tap_state_event_binding_spec,
)
from .chosen_color_event_bindings import CHOSEN_COLOR_CAST_VARIANTS
from .chosen_type_event_bindings import CHOSEN_TYPE_EVENT_VARIANTS
from .explore_event_bindings import CREATURE_EXPLORE_VARIANT
from .mutate_event_bindings import MUTATE_SOURCE_VARIANT, MUTATE_TRIGGER_TEMPLATE
from ..rules.first_own_turn_life_loss import TEMPLATE as FIRST_OWN_TURN_LIFE_LOSS_TEMPLATE
from ..rules.event_damage_sources import COMMANDER_COMBAT_DAMAGE_BINDING
from ..rules.entry_permanent_results import UNTAPPED_ENTRY_TAP_VARIANT
from ..rules.library_creature_arrival import (
    LAND_VARIANT as LIBRARY_LAND_ARRIVAL_VARIANT, VARIANT as LIBRARY_CREATURE_ARRIVAL_VARIANT,
)
from .public_event_closure_variants import (
    MULTI_EVENT_BINDING_CLOSURE_VARIANTS, PUBLIC_ACTION_VARIANTS,
    PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
)
from ..rules.event_spell_copy import INSTANT_COPY_COUNTER_TEMPLATE

FIXED_COUNTER_EVENT_TRIGGER_MECHANIC = "fixed-counter-event-trigger"
FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC = "fixed-typed-event-effect-trigger"
FIXED_SPELL_CAST_CHARACTERISTIC_MECHANIC = "trigger-event-spell-cast-fixed-characteristics"
_ZONE_CHANGE_MECHANIC = "trigger-event-normalized-zone-change"
_CARD_DRAW_MECHANIC = "trigger-event-normalized-card-draw"
_DAMAGE_MECHANIC = "trigger-event-normalized-damage"
_RECEIVED_DAMAGE_MECHANIC = "trigger-event-normalized-received-damage"

FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS = frozenset({
    COMMANDER_COMBAT_DAMAGE_BINDING,
    MUTATE_TRIGGER_TEMPLATE,
    "fixed-counter-controller-wins-clash-trigger-v1",
    FIRST_OWN_TURN_LIFE_LOSS_TEMPLATE,
    'fixed-counter-creature-explore-trigger-v1',
    "fixed-counter-step-trigger-v1",
    CONTROLLER_SACRIFICE_LIFE_TEMPLATE,
    ENTRY_SACRIFICE_POWER_DRAW_TEMPLATE,
    ATTACK_SACRIFICE_STAT_TEMPLATE,
    "fixed-counter-upkeep-target-hand-life-v1",
    "fixed-counter-controlled-land-entry-trigger-v1",
    "fixed-counter-controller-spell-cast-trigger-v1",
    "fixed-counter-spell-cast-trigger-v1",
    LINKED_PLAYER_CAST_MILL_TEMPLATE,
    "fixed-counter-spell-cast-characteristic-trigger-v1",
    "fixed-counter-source-attacks-trigger-v1",
    "fixed-counter-direct-player-attack-v1",
    "fixed-counter-controller-life-gain-trigger-v1",
    "fixed-counter-controller-card-draw-trigger-v1",
    "fixed-counter-controller-second-draw-trigger-v1",
    "fixed-counter-permanent-entry-trigger-v1",
    "fixed-counter-artifact-entry-trigger-v1",
    "fixed-counter-creature-entry-trigger-v1",
    "fixed-counter-enchantment-entry-trigger-v1",
    "fixed-counter-subtype-entry-trigger-v1",
    "fixed-counter-creature-death-trigger-v1",
    "fixed-counter-source-vehicle-entry-trigger-v1",
    "fixed-counter-source-vehicle-death-trigger-v1",
    "fixed-counter-source-graveyard-trigger-v1",
    "fixed-counter-source-combat-damage-player-trigger-v1",
    "fixed-counter-source-combat-damage-opponent-trigger-v1",
    "fixed-counter-source-damage-opponent-trigger-v1",
    "fixed-counter-source-dealt-damage-trigger-v1",
    "fixed-counter-source-received-damage-trigger-v1",
    LINKED_PLAYER_RECEIVED_DAMAGE_TEMPLATE,
    "fixed-counter-source-received-combat-damage-trigger-v1",
    "fixed-counter-targeted-receiving-damage-v1",
    "fixed-counter-targeted-receiving-life-prohibition-v1",
    "fixed-counter-public-zone-trigger-v1",
    "fixed-counter-public-damage-trigger-v1",
    "fixed-counter-public-damage-dealer-response-v1",
    "fixed-counter-source-graveyard-arrival-shuffle-v1",
    "fixed-counter-source-graveyard-arrival-owner-shuffle-v1",
    "fixed-counter-opponent-damage-source-counters-optional-v1",
    "fixed-counter-recipient-damage-source-counters-optional-v1",
    "fixed-counter-opponent-damage-untapped-source-draw-v1",
    "fixed-counter-public-attack-trigger-v1",
    "fixed-counter-public-block-trigger-v1",
    "fixed-counter-public-cycle-trigger-v1",
    "fixed-counter-public-face-up-trigger-v1",
    "fixed-counter-public-designation-trigger-v1",
    "fixed-counter-public-multi-event-trigger-v1",
    GRAVEYARD_CREATURE_TRANSITIONS_TEMPLATE,
    CREATURE_DEATH_OR_LIBRARY_GRAVEYARD_TEMPLATE,
    "fixed-counter-public-room-door-trigger-v1",
    "fixed-counter-opponent-card-draw-trigger-v1",
    "fixed-counter-public-second-draw-trigger-v1",
    "fixed-counter-entry-return-public-zone-trigger-v1",
    "fixed-counter-heroic-spell-cast-trigger-v1",
    "fixed-counter-magecraft-spell-action-trigger-v1",
    INSTANT_COPY_COUNTER_TEMPLATE,
    "fixed-counter-constellation-entry-trigger-v1",
    "fixed-counter-battalion-attack-trigger-v1",
    "fixed-counter-public-state-source-zone-trigger-v1",
    "fixed-counter-tap-state-trigger-v1",
    "fixed-counter-placement-occurrence-trigger-v1",
})
FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS = frozenset(
    template_id.replace("fixed-counter-", "fixed-typed-effect-", 1)
    for template_id in FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS
)
OPTIONAL_FIXED_COUNTER_EVENT_TRIGGER_MECHANIC = "optional-fixed-counter-event-trigger"
OPTIONAL_COUNTER_PLACEMENT_OPERATION = "offer_optional_counter_placement"

_COUNTER_PLACEMENT_OPERATIONS = frozenset({
    "place_counter_batch",
    "place_counters",
    "place_counters_on_set",
    "place_counters_on_targets",
    "place_player_counters",
})
_ABILITY_WORD_PUBLIC_EVENT_VARIANTS = frozenset({
    "heroic_source_targeted",
    "magecraft_instant_or_sorcery",
    "constellation_controlled_enchantment",
    "constellation_source_or_controlled_enchantment",
    "controlled_enchantment_entry_or_room_unlock",
    "battalion_source_and_two_others_attack",
})
PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS = frozenset({
    *TOKEN_CREATION_VARIANTS,
    *CRIME_VARIANTS,
    *CHOSEN_COLOR_CAST_VARIANTS,
    *CHOSEN_TYPE_EVENT_VARIANTS,
    CREATURE_EXPLORE_VARIANT,
    MUTATE_SOURCE_VARIANT,
    "controller_wins_clash",
    'player_expend',
    OWNED_ZONE_EXILE_VARIANT,
    LIBRARY_CREATURE_ARRIVAL_VARIANT,
    LIBRARY_LAND_ARRIVAL_VARIANT,
    'ordinary_land_mana_tap',
    'opponent_land_enters_with_other_arrival',
    'public_waterbend',
    'public_ring_temptation', 'public_ring_bearer_choice',
    QUALIFIED_DAMAGE_BATCH_VARIANT, QUALIFIED_DAMAGE_SINGULAR_VARIANT,
    TAP_STATE_EVENT_VARIANT,
    "source_" + TAP_STATE_EVENT_VARIANT,
    *PUBLIC_ACTION_VARIANTS,
    UNTAPPED_ENTRY_TAP_VARIANT,
})
_ALL_PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS = frozenset({
    *PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
    *COUNTER_EVENT_VARIANTS,
    *PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
    *MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
})
_NONCOUNTER_PUBLIC_EVENT_VARIANTS = (
    _ALL_PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS
    - TAP_STATE_EVENT_VARIANTS - COUNTER_EVENT_VARIANTS
    - {QUALIFIED_DAMAGE_BATCH_VARIANT, QUALIFIED_DAMAGE_SINGULAR_VARIANT}
)
_ONE_OR_MORE_PUBLIC_EVENT_VARIANTS = frozenset({
    QUALIFIED_DAMAGE_BATCH_VARIANT,
    "one_or_more_qualified_attack",
    OWNED_ZONE_EXILE_VARIANT,
    LIBRARY_CREATURE_ARRIVAL_VARIANT,
    LIBRARY_LAND_ARRIVAL_VARIANT,
    AGGREGATED_ZONE_VARIANT,
    "controller_attack_batch",
    "controller_attack_batch_at_least_2",
    "controller_attack_batch_at_least_3",
    "one_or_more_controlled_tokens_enter",
    "one_or_more_controlled_creatures_combat_damage_player",
    "one_or_more_controlled_artifact_creatures_combat_damage_player",
    *{
        variant for variant in PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS
        if variant.startswith("one_or_more_controller_") and "leave_graveyard" in variant
    },
})

_SCHEDULED_TRIGGER = re.compile(
    r"^At the beginning of "
    r"(?P<schedule>your upkeep|each upkeep|your draw step|your end step|each end step|"
    r"the end step|combat on your turn|each combat|your first main phase|your precombat main phase|"
    r"your second main phase|your postcombat main phase), (?P<body>.+)$",
    re.IGNORECASE,
)
_CONTROLLED_LAND_ENTRY_TRIGGER = re.compile(r"^(?:Landfall\s+[—-]\s+)?Whenever a land you control enters, (?P<body>.+)$", re.IGNORECASE)
_SOURCE_ATTACK_TRIGGER = re.compile(r"^When(?:ever)? this creature attacks, (?P<body>.+)$", re.IGNORECASE)
_CONTROLLER_LIFE_GAIN_TRIGGER = re.compile(r"^Whenever you gain life, (?P<body>.+)$", re.IGNORECASE)
_CONTROLLER_CARD_DRAW_TRIGGER = re.compile(r"^Whenever you draw a card, (?P<body>.+)$", re.IGNORECASE)
_CONTROLLER_SECOND_DRAW_TRIGGER = re.compile(r"^Whenever you draw your second card each turn, (?P<body>.+)$", re.IGNORECASE)
_SUBTYPE_ENTRY_TRIGGER = re.compile(
    r"^Whenever "
    r"(?:(?P<this_source>this (?:artifact|creature|enchantment|permanent)) or )?"
    r"(?P<article>another|a|an) "
    r"(?P<subtype>[A-Z][A-Za-z'-]*)"
    r"(?: (?P<relation>you control|an opponent controls|you don't control))? "
    r"enters, (?P<body>.+)$",
)
_SOURCE_ARTIFACT_SUBTYPE_ZONE_TRIGGER = re.compile(
    r"^When this (?:Vehicle|Spacecraft) (?P<transition>enters|dies), (?P<body>.+)$", re.IGNORECASE,
)
_SOURCE_GRAVEYARD_TRIGGER = re.compile(
    r"^When this (?P<kind>artifact|Aura|enchantment|land) is put into a graveyard from the battlefield, (?P<body>.+)$",
    re.IGNORECASE,
)
_SOURCE_DAMAGE_TRIGGER = re.compile(
    r"^When(?:ever)? this creature (?P<event>deals combat damage to a player|"
    r"deals combat damage to an opponent|deals damage to a player|deals damage to an opponent|"
    r"is dealt damage), (?P<body>.+)$",
    re.IGNORECASE,
)
_ZONE_SUBJECT_TYPES = frozenset({"artifact", "creature", "enchantment", "land", "permanent"})
_ZONE_SUBJECT_EVENTS = frozenset({
    FixedCounterTriggerEvent.PERMANENT_ENTER,
    FixedCounterTriggerEvent.ARTIFACT_ENTER,
    FixedCounterTriggerEvent.CREATURE_ENTER,
    FixedCounterTriggerEvent.ENCHANTMENT_ENTER,
    FixedCounterTriggerEvent.CREATURE_DIES,
})
_SOURCE_DAMAGE_TEMPLATES = {
    "source_combat_damage_player": "fixed-counter-source-combat-damage-player-trigger-v1",
    "source_combat_damage_opponent": "fixed-counter-source-combat-damage-opponent-trigger-v1",
    "source_damage_opponent": "fixed-counter-source-damage-opponent-trigger-v1",
    "source_damage_player": "fixed-counter-source-damage-player-trigger-v1",
}
_EVENT_TEMPLATES = {
    FixedCounterTriggerEvent.SOURCE_VEHICLE_ENTER: "fixed-counter-source-vehicle-entry-trigger-v1",
    FixedCounterTriggerEvent.SOURCE_VEHICLE_DIES: "fixed-counter-source-vehicle-death-trigger-v1",
    FixedCounterTriggerEvent.SOURCE_GRAVEYARD: "fixed-counter-source-graveyard-trigger-v1",
    FixedCounterTriggerEvent.SOURCE_DEALT_DAMAGE: "fixed-counter-source-received-damage-trigger-v1",
    FixedCounterTriggerEvent.SOURCE_RECEIVED_COMBAT_DAMAGE: "fixed-counter-source-received-combat-damage-trigger-v1",
    FixedCounterTriggerEvent.STEP_BEGIN: "fixed-counter-step-trigger-v1",
    FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER: "fixed-counter-controlled-land-entry-trigger-v1",
    FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST: "fixed-counter-controller-spell-cast-trigger-v1",
    FixedCounterTriggerEvent.SOURCE_ATTACKS: "fixed-counter-source-attacks-trigger-v1",
    FixedCounterTriggerEvent.CONTROLLER_LIFE_GAIN: "fixed-counter-controller-life-gain-trigger-v1",
    FixedCounterTriggerEvent.CONTROLLER_CARD_DRAW: "fixed-counter-controller-card-draw-trigger-v1",
    FixedCounterTriggerEvent.CONTROLLER_SECOND_DRAW: "fixed-counter-controller-second-draw-trigger-v1",
    FixedCounterTriggerEvent.PERMANENT_ENTER: "fixed-counter-permanent-entry-trigger-v1",
    FixedCounterTriggerEvent.ARTIFACT_ENTER: "fixed-counter-artifact-entry-trigger-v1",
    FixedCounterTriggerEvent.CREATURE_ENTER: "fixed-counter-creature-entry-trigger-v1",
    FixedCounterTriggerEvent.ENCHANTMENT_ENTER: "fixed-counter-enchantment-entry-trigger-v1",
    FixedCounterTriggerEvent.CREATURE_DIES: "fixed-counter-creature-death-trigger-v1",
}
_EVENT_MECHANICS = {
    FixedCounterTriggerEvent.STEP_BEGIN: (),
    FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST: ("trigger-event-normalized-spell-cast",),
    FixedCounterTriggerEvent.SOURCE_ATTACKS: ("trigger-event-normalized-self-attack",),
    FixedCounterTriggerEvent.CONTROLLER_LIFE_GAIN: ("trigger-event-normalized-life-gain",),
    FixedCounterTriggerEvent.CONTROLLER_CARD_DRAW: (_CARD_DRAW_MECHANIC,),
    FixedCounterTriggerEvent.CONTROLLER_SECOND_DRAW: (_CARD_DRAW_MECHANIC,),
    FixedCounterTriggerEvent.PERMANENT_ENTER: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.ARTIFACT_ENTER: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.CREATURE_ENTER: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.ENCHANTMENT_ENTER: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.CREATURE_DIES: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.SOURCE_VEHICLE_ENTER: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.SOURCE_VEHICLE_DIES: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.SOURCE_GRAVEYARD: (_ZONE_CHANGE_MECHANIC,),
    FixedCounterTriggerEvent.SOURCE_DEALS_DAMAGE: (_DAMAGE_MECHANIC,),
    FixedCounterTriggerEvent.SOURCE_DEALT_DAMAGE: (_DAMAGE_MECHANIC, _RECEIVED_DAMAGE_MECHANIC),
    FixedCounterTriggerEvent.SOURCE_RECEIVED_COMBAT_DAMAGE: (_DAMAGE_MECHANIC, _RECEIVED_DAMAGE_MECHANIC),
}
_STEP_VARIANTS = {
    "your upkeep": ("upkeep", True),
    "each upkeep": ("upkeep", False),
    "your draw step": ("draw", True),
    "your end step": ("end_step", True),
    "each end step": ("end_step", False),
    "the end step": ("end_step", False),
    "combat on your turn": ("beginning_combat", True),
    "each combat": ("beginning_combat", False),
    'your first main phase': ('main', True),
    'your precombat main phase': ('main', True),
    'your second main phase': ('main', True),
    'your postcombat main phase': ('main', True),
}
_MAIN_PHASE_VARIANTS = {
    'your first main phase': 'precombat_main',
    'your precombat main phase': 'precombat_main',
    'your second main phase': 'postcombat_main',
    'your postcombat main phase': 'postcombat_main',
}
_SOURCE_DAMAGE_VARIANTS = {
    "deals combat damage to a player": "source_combat_damage_player",
    "deals combat damage to an opponent": "source_combat_damage_opponent",
    "deals damage to an opponent": "source_damage_opponent",
    "deals damage to a player": "source_damage_player",
    "is dealt damage": "source_dealt_damage",
}
_SIMPLE_FIXED_TRIGGERS = (
    (_CONTROLLED_LAND_ENTRY_TRIGGER, FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER, "controlled_land"),
    (_SOURCE_ATTACK_TRIGGER, FixedCounterTriggerEvent.SOURCE_ATTACKS, "source_attacks"),
    (_CONTROLLER_LIFE_GAIN_TRIGGER, FixedCounterTriggerEvent.CONTROLLER_LIFE_GAIN, "controller_life_gain"),
    (_CONTROLLER_CARD_DRAW_TRIGGER, FixedCounterTriggerEvent.CONTROLLER_CARD_DRAW, "controller_card_draw"),
    (_CONTROLLER_SECOND_DRAW_TRIGGER, FixedCounterTriggerEvent.CONTROLLER_SECOND_DRAW, "controller_second_draw"),
)
_OPPONENT_CREATURE_NONDECLARATION_TAP_VARIANT = "opponent_creature_nondeclaration_tap"


class FixedCounterZoneController(str, Enum):
    """Closed controller relations for public zone-change subjects."""

    ANY = "any"
    SOURCE = "source_controller"
    OPPONENT = "opponent"


@dataclass(frozen=True, slots=True)
class FixedCounterZoneSubject:
    """Immutable public subject predicate for one normalized zone event."""

    permanent_type: str
    controller: FixedCounterZoneController
    exclude_source: bool = False
    token: bool | None = None
    subtype: str | None = None
    include_source: bool = False

    def __post_init__(self) -> None:
        if self.permanent_type not in _ZONE_SUBJECT_TYPES - {"land"}:
            raise ValueError("Fixed counter zone subjects require a closed type")
        if not isinstance(self.controller, FixedCounterZoneController):
            raise ValueError("Fixed counter zone subjects require a closed controller relation")
        if type(self.exclude_source) is not bool:
            raise ValueError("Fixed counter zone subject exclusion must be a boolean")
        if self.token is not None and type(self.token) is not bool:
            raise ValueError("Fixed counter zone subject token state must be boolean or absent")
        if self.subtype is not None:
            normalized_subtype = self.subtype.casefold()
            if (
                self.permanent_type != "permanent"
                or re.fullmatch(r"[a-z][a-z'-]*", normalized_subtype) is None
                or normalized_subtype in _ZONE_SUBJECT_TYPES
            ):
                raise ValueError(
                    "Fixed counter zone subject subtypes must be one closed "
                    "non-type word over permanent-entry facts"
                )
            object.__setattr__(self, "subtype", normalized_subtype)
        if type(self.include_source) is not bool:
            raise ValueError("Fixed counter zone subject source inclusion must be a boolean")
        if self.include_source and (self.subtype is None or self.exclude_source):
            raise ValueError(
                "Fixed counter zone source inclusion requires one subtype and "
                "cannot exclude the source"
            )

    @property
    def event_condition(self) -> Mapping[str, Any] | None:
        conditions: list[Mapping[str, Any]] = []
        if self.controller is FixedCounterZoneController.SOURCE:
            conditions.append({"field": "controller", "op": "eq", "value": "$source.controller"})
        elif self.controller is FixedCounterZoneController.OPPONENT:
            conditions.append({"field": "controller", "op": "ne", "value": "$source.controller"})
        if self.subtype is not None:
            subtype_condition: Mapping[str, Any] = {"field": "subtypes", "op": "contains_any", "value": [self.subtype]}
            conditions.append(
                {"any": [{"field": "card", "op": "eq", "value": "$source.ref"}, subtype_condition]}
                if self.include_source else subtype_condition
            )
        if self.exclude_source:
            conditions.append({"field": "card", "op": "ne", "value": "$source.ref"})
        if self.token is not None:
            conditions.append({"field": "token", "op": "eq", "value": self.token})
        if not conditions:
            return {"field": "token", "op": "in", "value": [False, True]}
        return conditions[0] if len(conditions) == 1 else {"all": conditions}

    @property
    def variant(self) -> str:
        token = "token" if self.token is True else "nontoken" if self.token is False else "any_object"
        source = "other" if self.exclude_source else "including_source"
        values = [self.permanent_type, self.controller.value, source, token]
        if self.subtype is not None:
            values.append(f"subtype-{self.subtype}")
        return ":".join(values)


@dataclass(frozen=True, slots=True)
class FixedCounterTriggerBinding:
    """Immutable event subscription shared by closed fixed-effect triggers."""

    event: FixedCounterTriggerEvent
    variant: str
    body: str
    zone_subject: FixedCounterZoneSubject | None = None
    spell_subject: FixedSpellCastSubject | None = None
    public_condition: Mapping[str, Any] | None = None
    public_active_zone: str | None = None
    public_mechanic: str | None = None
    public_template_id: str | None = None
    public_capabilities: tuple[str, ...] = ()
    public_state_condition: PublicTriggerCondition | None = None
    attacked_player_life: bool = False
    minimum_declared_attack_power: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.event, FixedCounterTriggerEvent):
            raise ValueError("Fixed counter triggers require a closed event")
        if type(self.variant) is not str or not self.variant:
            raise ValueError("Fixed counter trigger variants must be nonempty")
        if type(self.body) is not str or not self.body:
            raise ValueError("Fixed counter trigger bodies must be nonempty")
        if type(self.attacked_player_life) is not bool or self.attacked_player_life and (
            self.event is not FixedCounterTriggerEvent.SOURCE_ATTACKS or self.variant != 'source_attacks'
            or self.public_mechanic is not None or self.public_state_condition is not None
        ):
            raise ValueError('Attacked-player life requires one source attack')
        if self.minimum_declared_attack_power is not None and (
            type(self.minimum_declared_attack_power) is not int or self.minimum_declared_attack_power < 1
            or self.event is not FixedCounterTriggerEvent.SOURCE_ATTACKS or self.variant != "source_attacks"
            or self.attacked_player_life or self.public_state_condition is not None or self.public_mechanic is not None
        ):
            raise ValueError("Declared attack power requires one source attack and a fixed threshold")
        if self.public_mechanic is None and (self.event in _ZONE_SUBJECT_EVENTS) != (self.zone_subject is not None):
            raise ValueError("Fixed counter zone-change events require exactly one typed subject")
        if self.public_mechanic is None and (
            (self.event is FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST) != (self.spell_subject is not None)
        ):
            raise ValueError("Fixed spell-cast events require exactly one typed subject")
        validate_public_trigger_metadata(self)
        if self.public_state_condition is not None and not isinstance(self.public_state_condition, PublicTriggerCondition):
            raise ValueError("Intervening-if triggers require one typed public-state condition")

    @property
    def template_id(self) -> str:
        if self.public_template_id is not None:
            return self.public_template_id
        if self.event is FixedCounterTriggerEvent.SOURCE_DEALS_DAMAGE:
            return _SOURCE_DAMAGE_TEMPLATES[self.variant]
        if self.zone_subject is not None and self.zone_subject.subtype is not None:
            return "fixed-counter-subtype-entry-trigger-v1"
        if self.event is FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST:
            if self.spell_subject is not None and self.spell_subject.characteristic_query is not None:
                return "fixed-counter-spell-cast-characteristic-trigger-v1"
            if self.variant not in {"noncreature", "instant_or_sorcery"}:
                return "fixed-counter-spell-cast-trigger-v1"
        return _EVENT_TEMPLATES[self.event]

    @property
    def typed_effect_template_id(self) -> str:
        """Return the generic typed-effect composition identity."""
        return self.template_id.replace("fixed-counter-", "fixed-typed-effect-", 1)

    @property
    def active_zone(self) -> str:
        if self.public_active_zone is not None:
            return self.public_active_zone
        if self.spell_subject is not None and self.spell_subject.source_spell:
            return "stack"
        return "battlefield"

    @property
    def explicit_capabilities(self) -> tuple[str, ...]:
        from ..received_damage_model import RECEIVED_DAMAGE_CAPABILITY
        from ..rules.attacked_player_life import ATTACKED_PLAYER_LIFE_CAPABILITY
        from ..characteristic_fragments import characteristic_quantity_capabilities
        from ..public_history_query_model import public_history_query_dependencies
        from ..other_spell_history_model import other_spell_self_cast_condition_capabilities
        from ..rules.spell_cast_events import (
            SOURCE_KICKED_CAST_CAPABILITIES, source_kicked_cast_condition_matches,
            spell_cast_keyword_condition_dependencies,
        )
        from ..rules.x_cost_spell_history import FIRST_X_COST_TRIGGER_CAPABILITY

        receiving = (RECEIVED_DAMAGE_CAPABILITY,) if self.event in {
            FixedCounterTriggerEvent.SOURCE_DEALT_DAMAGE, FixedCounterTriggerEvent.SOURCE_RECEIVED_COMBAT_DAMAGE,
        } else ()
        state_dict = self.public_state_condition.to_dict() if self.public_state_condition is not None else {}
        ordinal = self.spell_subject.qualified_ordinal_spec if self.spell_subject is not None else None
        cast_condition = self.spell_subject.event_condition if self.spell_subject is not None else None
        x_cost_ordinal = (
            (FIRST_X_COST_TRIGGER_CAPABILITY,)
            if self.spell_subject is not None and self.spell_subject.x_cost_spell_number is not None else ()
        )
        return (
            *receiving,
            *self.public_capabilities,
            *characteristic_quantity_capabilities(state_dict),
            *((ATTACKED_PLAYER_LIFE_CAPABILITY,) if self.attacked_player_life else ()),
            *((DECLARED_ATTACK_POWER_CAPABILITY,) if self.minimum_declared_attack_power is not None else ()),
            *spell_cast_keyword_condition_dependencies(cast_condition),
            *other_spell_self_cast_condition_capabilities(cast_condition),
            *(SOURCE_KICKED_CAST_CAPABILITIES if source_kicked_cast_condition_matches(cast_condition) else ()),
            *x_cost_ordinal,
            *(ordinal.capability_dependencies if ordinal else ()),
            *public_history_query_dependencies(state_dict),
            *(("trigger.event.spell_cast_creature_target",)
              if self.spell_subject is not None and self.spell_subject.targets_creature else ()),
        )

    @property
    def event_mechanics(self) -> tuple[str, ...]:
        """Return only the normalized-event owners this binding consumes."""
        if (
            self.event is FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST
            and self.spell_subject is not None
            and (self.spell_subject.characteristic_query is not None or self.spell_subject.extended)
        ):
            return ("trigger-event-normalized-spell-cast", FIXED_SPELL_CAST_CHARACTERISTIC_MECHANIC)
        if self.public_mechanic is not None:
            return (self.public_mechanic,)
        return _EVENT_MECHANICS[self.event]

    @property
    def _base_event_condition(self) -> Mapping[str, Any] | None:
        if self.public_mechanic is not None:
            return self.public_condition
        if self.zone_subject is not None:
            return self.zone_subject.event_condition
        if self.event is FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER:
            return {"field": "controller", "op": "eq", "value": "$source.controller"}
        if self.event is FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST:
            assert self.spell_subject is not None
            return self.spell_subject.event_condition
        if self.event is FixedCounterTriggerEvent.SOURCE_ATTACKS:
            return {"field": "card", "op": "eq", "value": "$source.ref"}
        if self.event in {
            FixedCounterTriggerEvent.SOURCE_VEHICLE_ENTER,
            FixedCounterTriggerEvent.SOURCE_VEHICLE_DIES,
            FixedCounterTriggerEvent.SOURCE_GRAVEYARD,
        }:
            return None
        if self.event is FixedCounterTriggerEvent.SOURCE_DEALS_DAMAGE:
            conditions: list[Mapping[str, Any]] = [{"field": "target_kind", "op": "eq", "value": "player"}]
            if "combat_damage" in self.variant:
                conditions.append({"field": "combat", "op": "truthy", "value": True})
            if self.variant.endswith("opponent"):
                conditions.append({"field": "target", "op": "ne", "value": "$source.controller"})
            conditions.append(source_damage_incarnation_condition())
            return {"all": conditions}
        if self.event in {FixedCounterTriggerEvent.SOURCE_DEALT_DAMAGE, FixedCounterTriggerEvent.SOURCE_RECEIVED_COMBAT_DAMAGE}:
            recipient = {"field": "target", "op": "eq", "value": "$source.ref"}
            return {"all": [recipient, {"field": "combat", "op": "eq", "value": True}]} if self.event is FixedCounterTriggerEvent.SOURCE_RECEIVED_COMBAT_DAMAGE else recipient
        if self.event in {
            FixedCounterTriggerEvent.CONTROLLER_LIFE_GAIN,
            FixedCounterTriggerEvent.CONTROLLER_CARD_DRAW,
            FixedCounterTriggerEvent.CONTROLLER_SECOND_DRAW,
        }:
            return {"field": "player", "op": "eq", "value": "$source.controller"}
        step, controller_only = _STEP_VARIANTS[self.variant]
        conditions = [{"field": "step", "op": "eq", "value": step}]
        if (phase := _MAIN_PHASE_VARIANTS.get(self.variant)) is not None:
            conditions.append({'field': 'phase', 'op': 'eq', 'value': phase})
        if self.variant == "your second main phase":
            from ..extra_combat_model import LATER_MAIN_PHASE_FIELD
            conditions.append({"field": LATER_MAIN_PHASE_FIELD, "op": "ne", "value": True})
        if controller_only:
            conditions.insert(0, {"field": "player", "op": "eq", "value": "$source.controller"})
        return {"all": conditions}

    @property
    def event_condition(self) -> Mapping[str, Any] | None:
        if self.minimum_declared_attack_power is not None:
            return declared_attack_power_condition(self.minimum_declared_attack_power)
        if self.attacked_player_life:
            from ..rules.attacked_player_life import attacked_player_life_condition
            return attacked_player_life_condition()
        condition = self._base_event_condition
        if self.public_state_condition is None:
            return condition
        public_condition = {
            "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
            "op": "truthy",
            "value": True,
            "condition": self.public_state_condition.to_dict(),
        }
        if condition is None:
            return public_condition
        subscriptions = FixedEventSubscriptionSet.from_condition(condition)
        if subscriptions is not None:
            return subscriptions.with_shared_condition(public_condition).to_condition()
        return {"all": [condition, public_condition]}


def _public_binding(spec):
    return public_binding_from_spec(
        spec, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )


def _ordinal_draw_binding(ordinal: int, body: str) -> FixedCounterTriggerBinding:
    from .public_event_binding_spec import FixedPublicEventBindingSpec
    return _public_binding(FixedPublicEventBindingSpec(
        event="card.drawn", variant="controller_card_draw", body=body,
        template_id="fixed-counter-controller-card-draw-trigger-v1",
        mechanic=_CARD_DRAW_MECHANIC,
        condition={"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "draw_ordinal", "op": "eq", "value": ordinal},
        ]},
    ))


def _source_event_trigger_binding(material_line: str) -> FixedCounterTriggerBinding | None:
    if (vehicle := _SOURCE_ARTIFACT_SUBTYPE_ZONE_TRIGGER.fullmatch(material_line)) is not None:
        transition = vehicle.group("transition").casefold()
        return FixedCounterTriggerBinding(
            event=(
                FixedCounterTriggerEvent.SOURCE_VEHICLE_DIES
                if transition == "dies" else FixedCounterTriggerEvent.SOURCE_VEHICLE_ENTER
            ),
            variant=f"source_vehicle_{transition}", body=vehicle.group("body"),
        )
    if (graveyard := _SOURCE_GRAVEYARD_TRIGGER.fullmatch(material_line)) is not None:
        return FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.SOURCE_GRAVEYARD,
            variant=f"source_{graveyard.group('kind').casefold()}_graveyard",
            body=graveyard.group("body"),
        )
    from ..native_rules import native
    if vehicle_body := native.DamageEventBindings.vehicle_artifact_treasure_body(material_line):
        return FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.SOURCE_DEALS_DAMAGE,
            variant="source_combat_damage_player", body=vehicle_body,
        )
    source_damage = re.fullmatch(r"Whenever a source deals damage to this creature, (?P<body>.+)", material_line, re.IGNORECASE)
    if source_damage is not None and re.search(r"\bthat source\b", source_damage.group("body"), re.IGNORECASE) is None:
        return FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.SOURCE_DEALT_DAMAGE,
            variant="source_dealt_damage", body=source_damage.group("body"),
        )
    if (damage := _SOURCE_DAMAGE_TRIGGER.fullmatch(material_line)) is not None:
        event = damage.group("event").casefold()
        return FixedCounterTriggerBinding(
            event=(
                FixedCounterTriggerEvent.SOURCE_DEALT_DAMAGE
                if event == "is dealt damage" else FixedCounterTriggerEvent.SOURCE_DEALS_DAMAGE
            ),
            variant=_SOURCE_DAMAGE_VARIANTS[event], body=damage.group("body"),
        )
    return None


def _public_state_source_self_trigger_binding(
    material_line: str, *, card_name: str | None,
) -> FixedCounterTriggerBinding | None:
    return _public_binding(public_state_source_self_trigger_spec(material_line, card_name=card_name))


def _public_trigger_binding(
    material_line: str, *, card_name: str | None,
) -> FixedCounterTriggerBinding | None:
    from .committed_nonland_mill import committed_nonland_mill_binding_spec
    from .counter_movement_templates import departure_counter_token_binding, source_departure_counter_transfer_binding

    if departure := departure_counter_token_binding(
        material_line, binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    ):
        return departure
    if source_transfer := source_departure_counter_transfer_binding(material_line, card_name=card_name):
        return _public_binding(source_transfer)
    spec = committed_nonland_mill_binding_spec(material_line) or public_trigger_binding_spec(material_line, card_name=card_name)
    if spec is None:
        return None
    from .attacking_card_entry_templates import source_graveyard_attacking_entry_binding
    return _public_binding(source_graveyard_attacking_entry_binding(spec))


def _opponent_creature_nondeclaration_tap_draw(material_line, *, card_name):
    from .draw_templates import fixed_draw_effect_template
    from .optional_effect_templates import fixed_optional_effect_template

    spec = tap_state_event_binding_spec(material_line, card_name=card_name)
    condition = {"all": [
        {"all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "controller", "op": "ne", "value": "$source.controller"},
        ]},
        {"field": "declared_attacker", "op": "eq", "value": False},
    ]}
    if (spec is None or (spec.event, spec.variant) != ("permanent.tap", TAP_STATE_EVENT_VARIANT)
            or spec.condition != condition):
        return None
    counter_match = re.fullmatch(
        r"put a \+1/\+1 counter on (?P<target>this creature|.+?)\.", " ".join(spec.body.split()), re.IGNORECASE,
    )
    if counter_match is not None and (
        counter_match["target"].casefold() == "this creature"
        or (card_name and SourceReferenceSpec(card_name).matches(counter_match["target"]))
    ):
        return _public_binding(replace(
            spec, variant=_OPPONENT_CREATURE_NONDECLARATION_TAP_VARIANT,
            body="put a +1/+1 counter on this creature.",
            template_id="fixed-opponent-creature-nondeclaration-tap-counter-v1",
        ))
    draw = fixed_optional_effect_template(spec.body, compile_effect=fixed_draw_effect_template)
    if draw is None or draw.effects != ({
        "op": "offer_optional_effect", "player": "$controller",
        "effects": [{"op": "draw", "player": "$controller", "count": 1, "private": True}],
    },):
        return None
    return _public_binding(replace(
        spec, variant=_OPPONENT_CREATURE_NONDECLARATION_TAP_VARIANT,
        template_id="fixed-opponent-creature-nondeclaration-tap-draw-v1",
    ))


def fixed_counter_trigger_binding(
    material_line: str,
    *,
    card_name: str | None = None,
    _source_normalized: bool = False,
    _graveyard_self_return: bool = True,
) -> FixedCounterTriggerBinding | None:
    if _graveyard_self_return:
        from .graveyard_self_return import graveyard_self_return_binding
        returned = graveyard_self_return_binding(material_line, card_name=card_name, compile_binding=lambda text:
            fixed_counter_trigger_binding(text, card_name=card_name, _source_normalized=_source_normalized, _graveyard_self_return=False))
        if returned is not None:
            return returned
    normalized = normalized_source_event_line(material_line, source_name=card_name, named_only=True) if not _source_normalized and card_name else None
    if normalized is not None:
        source_binding = fixed_counter_trigger_binding(normalized, card_name=card_name, _source_normalized=True)
        if source_binding is not None:
            return source_binding
    from .nonmana_activation_copy import nonmana_activation_copy_binding
    if activation_copy := nonmana_activation_copy_binding(material_line):
        return _public_binding(activation_copy)
    intervening = PUBLIC_INTERVENING_IF_TRIGGER.fullmatch(material_line)
    if intervening is not None:
        from .counter_placement_event_bindings import placement_copy_binding
        if copied := placement_copy_binding(material_line, card_name):
            return _public_binding(copied)
        if tap := _opponent_creature_nondeclaration_tap_draw(material_line, card_name=card_name):
            return tap
        prefix = intervening["prefix"].casefold()
        cond_text = intervening["condition"].replace("’", "'").casefold()
        if (
            (prefix in {
                "whenever another permanent you control is turned face up",
                "whenever a permanent you control is turned face up",
            } and cond_text == "it's a creature")
            or (prefix == "whenever a creature you control enters" and cond_text == "that creature is 1/1")
        ):
            if matched := _public_trigger_binding(material_line, card_name=card_name):
                return matched
        from .defended_attacker_payment import defended_attacker_binding
        if defended := defended_attacker_binding(intervening):
            return defended
        if (prefix == 'whenever this creature attacks a player'
                and intervening['condition'].casefold() == 'no opponent has more life than that player'):
            return FixedCounterTriggerBinding(
                event=FixedCounterTriggerEvent.SOURCE_ATTACKS,
                variant='source_attacks', body=intervening['body'], attacked_player_life=True,
            )
        return bind_public_intervening_trigger(
            intervening, card_name=card_name, compile_binding=fixed_counter_trigger_binding,
            compile_source_binding=_public_state_source_self_trigger_binding,
        )
    from .opponent_library_search_templates import library_observer_binding_spec
    if (observer := library_observer_binding_spec(material_line, card_name=card_name)) is not None:
        return _public_binding(observer)
    if (public := _public_trigger_binding(material_line, card_name=card_name)) is not None:
        return public
    if (source_event := _source_event_trigger_binding(material_line)) is not None:
        return source_event
    if (scheduled := _SCHEDULED_TRIGGER.fullmatch(material_line)) is not None:
        return FixedCounterTriggerBinding(
            event=FixedCounterTriggerEvent.STEP_BEGIN,
            variant=scheduled.group("schedule").casefold(), body=scheduled.group("body"),
        )
    for pattern, event, variant in _SIMPLE_FIXED_TRIGGERS:
        if (match := pattern.fullmatch(material_line)) is not None:
            return FixedCounterTriggerBinding(event=event, variant=variant, body=match.group("body"))
        if event is FixedCounterTriggerEvent.CONTROLLED_LAND_ENTER:
            if (spell_cast := fixed_spell_cast_binding_spec(material_line)) is not None:
                return FixedCounterTriggerBinding(
                    event=FixedCounterTriggerEvent.CONTROLLER_SPELL_CAST,
                    variant=spell_cast.binding_variant, body=spell_cast.body, spell_subject=spell_cast.subject,
                )
    if (ordinal_draw := re.fullmatch(
        r"When(?:ever)? you draw your (?P<ordinal>third|fourth) card (?:each turn|in a turn), (?P<body>.+)",
        material_line, re.IGNORECASE,
    )) is not None:
        return _ordinal_draw_binding({"third": 3, "fourth": 4}[ordinal_draw["ordinal"].casefold()], ordinal_draw["body"])
    if material_line.casefold().startswith("whenever you draw your fifth card "):
        from ..native_rules import native
        controller_fifth_draw_body = native.controller_fifth_draw_body
        if fifth_draw := controller_fifth_draw_body(material_line):
            return _ordinal_draw_binding(5, fifth_draw)
    result = _zone_change_trigger_binding(material_line, card_name=card_name) or _public_binding(
        aggregated_public_zone_event_binding_spec(material_line, card_name=card_name)
        or qualified_public_zone_event_binding_spec(material_line, card_name=card_name)
    )
    normalized = normalized_source_event_line(material_line, source_name=card_name) if not result and not _source_normalized and card_name else None
    return result or (fixed_counter_trigger_binding(normalized, card_name=card_name, _source_normalized=True) if normalized is not None else None)


def _nested_operations(value: Any) -> set[str]:
    result: set[str] = set()
    if isinstance(value, Mapping):
        operation = value.get("op")
        if isinstance(operation, str) and operation:
            result.add(operation)
        for child in value.values():
            result.update(_nested_operations(child))
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for child in value:
            result.update(_nested_operations(child))
    return result


def _event_runtime_coverage(
    binding: FixedCounterTriggerBinding, *, current_ability: bool, effect_mechanics=(), result_template_id=None,
) -> tuple[str, ...]:
    from .trigger_runtime_coverage import trigger_runtime_coverage
    return trigger_runtime_coverage(
        binding, current_ability=current_ability, effect_mechanics=effect_mechanics, result_template_id=result_template_id,
        qualified_zone_variant=QUALIFIED_ZONE_VARIANT,
        aggregated_zone_variant=AGGREGATED_ZONE_VARIANT,
        ability_word_public_event_variants=_ABILITY_WORD_PUBLIC_EVENT_VARIANTS,
        public_event_variants=_ALL_PUBLIC_EVENT_BINDING_CLOSURE_VARIANTS,
        counter_event_variants=COUNTER_EVENT_VARIANTS,
        one_or_more_variants=_ONE_OR_MORE_PUBLIC_EVENT_VARIANTS,
        multi_event_variants=MULTI_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _binding_effect_template(binding, body, *, card_name, effect_template):
    from .room_bindings import EERIE_VARIANT, OWN_DOOR_VARIANT, door_excess_life_result
    if binding.variant == "source_attacks":
        from .clash import defender_clash_trigger_result
        if result := defender_clash_trigger_result(binding, body):
            return result
    if binding.variant == "controller_wins_clash":
        from .bounded_hand_cast_templates import clash_win_hand_cast_trigger_result
        if result := clash_win_hand_cast_trigger_result(binding, body):
            return result
        return (None, (), None, ()), False
    if door_life := door_excess_life_result(binding, body):
        return door_life, True
    from .impulse_access_templates import upkeep_exile_type_tokens_trigger_result
    from .named_counter_bounce import optional_creature_or_arcane_source_counter
    from ..rules.paid_entrant_grant import compile_reward
    from .counter_placement_event_bindings import placement_copy_result
    if copied := placement_copy_result(binding, body):
        return copied
    if reward := compile_reward(binding, body):
        return reward, True
    if named_counter := optional_creature_or_arcane_source_counter(binding, body):
        return named_counter, True
    if exile_tokens := upkeep_exile_type_tokens_trigger_result(binding, body):
        return exile_tokens, True
    from .entry_keyword_nodes import entrant_keyword_counter_result
    if entry_result := entrant_keyword_counter_result(binding, body, card_name=card_name):
        return entry_result
    from .entrant_x_reflexive import entrant_x_binding_result
    from ..rules.first_own_turn_life_loss import VARIANT as FIRST_OWN_TURN_VARIANT, first_own_turn_loss_results
    if binding.variant == FIRST_OWN_TURN_VARIANT:
        return (FIRST_OWN_TURN_LIFE_LOSS_TEMPLATE, first_own_turn_loss_results(), None, ("cr-122-counters", "cr-121-drawing-a-card")), True
    from ..rules.artifact_graveyard_departure import VARIANT as ARTIFACT_DEPARTURE_VARIANT, departure_artifact_return_result
    if binding.variant == ARTIFACT_DEPARTURE_VARIANT:
        return departure_artifact_return_result(), True
    from ..rules.chosen_counter_placement import cast_chosen_counter_result
    if chosen_counter := cast_chosen_counter_result(binding, body):
        return chosen_counter, True
    if extended := _extended_binding_effect_template(binding, body):
        return extended
    compiled, current = entrant_x_binding_result(binding, body) or trigger_result_templates.bound_trigger_effect_template(
        binding, body, card_name=card_name, effect_template=effect_template,
        source_counter_variants=_NONCOUNTER_PUBLIC_EVENT_VARIANTS,
    )
    from .cycle_or_discard_bindings import CYCLE_OR_DISCARD_CAPABILITY
    from ..continuous_conditions import FixedPublicStateConditionKind
    older_source = getattr(binding.public_state_condition, "kind", None) is FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN
    if CYCLE_OR_DISCARD_CAPABILITY in binding.public_capabilities or older_source:
        from .source_self_effect_templates import pin_source_result_incarnation
        compiled = pin_source_result_incarnation(compiled)
    return compiled, current or binding.variant in {EERIE_VARIANT, OWN_DOOR_VARIANT}


def _counter_binding_accepts_result(binding, body_mechanics, *, effects, target_schema):
    from ..rules.entrant_x_reflexive import ENTRANT_X_MECHANIC, ENTRANT_X_VARIANT, entrant_x_node_capabilities
    if binding.variant == ENTRANT_X_VARIANT:
        return ENTRANT_X_MECHANIC in body_mechanics and bool(entrant_x_node_capabilities(effects=effects, target_schema=target_schema))
    from .committed_nonland_mill import source_enters_attacks_rad_result
    rad_result = source_enters_attacks_rad_result(binding, binding.body)
    if rad_result is not None and tuple(effects) == rad_result[1] and target_schema is None:
        return True
    return accepts_counter_binding_result(
        binding, body_mechanics, effects=effects, target_schema=target_schema,
        noncounter_variants=_NONCOUNTER_PUBLIC_EVENT_VARIANTS,
        public_action_variants=PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS,
    )


def _admitted_counter_trigger_result(binding, body, *, card_name, effect_template, optional):
    compiled, requires_current_ability = _binding_effect_template(
        binding, body, card_name=card_name, effect_template=effect_template,
    )
    template, effects, target_schema, body_mechanics = compiled
    if any(e.get("op") == "look_top_shared_type_reveal" for e in effects):
        return None
    from ..rules.optional_counter_capability_shapes import optional_public_counter_event_dependencies
    optional_public = (
        optional_public_counter_event_dependencies(binding.event.value, binding.event_condition, body_mechanics, effects, target_schema)
        if optional else ()
    )
    if optional_public is None:
        return None
    if template is None or not _COUNTER_PLACEMENT_OPERATIONS.intersection(_nested_operations(effects)) or not _counter_binding_accepts_result(
        binding, body_mechanics, effects=effects, target_schema=target_schema,
    ):
        return None
    return effects, target_schema, body_mechanics, requires_current_ability, optional_public


def _lower_trigger_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    binding: FixedCounterTriggerBinding,
    template_id: str,
    effects: tuple[Mapping[str, Any], ...],
    target_schema: Mapping[str, Any] | None,
    mechanics: tuple[str, ...],
    explicit_capabilities: tuple[str, ...],
    runtime_coverage: tuple[str, ...],
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    reason: str,
) -> OracleNode:
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=target_schema,
        trusted_mechanics=trusted_mechanics,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=(
            *explicit_capabilities,
            *crime_fact_dependencies(binding.public_state_condition.to_dict() if binding.public_state_condition is not None else None),
            *public_trigger_condition_capabilities(binding.public_state_condition, binding=binding),
        ),
    )
    from ..counter_placement_event_model import PLACEMENT_COPY_CAPABILITY
    if capability_registry is None and PLACEMENT_COPY_CAPABILITY in explicit_capabilities:
        from .dependency_gate import explicit_capabilities_gate
        gate = explicit_capabilities_gate(
            explicit_capabilities, capability_registry=None, capability_profile=capability_profile,
        )
    from ..day_night_model import day_night_toggle_profile_blocker

    # Both the counter and typed-result lowerings pass the original binding.
    if blocker := day_night_toggle_profile_blocker(
        binding.event.value, binding.explicit_capabilities, capability_profile,
    ):
        gate = replace(gate, blockers=(*gate.blockers, blocker))
    if capability_profile != "commander_review":
        from ..rules.reflexive_payment_shapes import attack_count_evasion_profile_blocker
        from ..targeted_graveyard_cast_model import paid_relative_cast_profile_blocker

        for check in (paid_relative_cast_profile_blocker, attack_count_evasion_profile_blocker):
            if blocker := check(effects, capability_profile):
                gate = replace(gate, blockers=(*gate.blockers, blocker))
    # A mechanic allowlist alone cannot authorize this compound result.
    if (capability_registry is None and binding.event is FixedCounterTriggerEvent.PERMANENT_ENTER
            and len(effects) == 4 and effects[0].get("card") == "$event.entry_object"):
        from ..rules.counter_placement_capability_shapes import (
            ENTRANT_REWARD_CAPABILITY, fixed_counter_placement_node_capabilities,
        )
        from .dependency_gate import explicit_capabilities_gate

        required = fixed_counter_placement_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if ENTRANT_REWARD_CAPABILITY in required:
            missing = explicit_capabilities_gate(
                required, capability_registry=None, capability_profile=capability_profile,
            )
            gate = replace(missing, blockers=tuple(dict.fromkeys((*gate.blockers, *missing.blockers))))
    residual_ids = (
        gate.blocked_residuals(residuals, text=line, span=span, reason=reason,)
    )
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone=binding.active_zone,
        event=binding.event.value,
        event_condition=binding.event_condition,
        lowerable=True,
        exact=not residual_ids,
        template_id=template_id,
        effects=effects,
        target_schema=target_schema,
        runtime_coverage=runtime_coverage,
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def fixed_counter_event_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    effect_template: Callable[..., tuple[
        str | None,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]],
    binding: FixedCounterTriggerBinding | None = None,
) -> OracleNode | None:
    """Lower one exact fixed counter effect over a normalized event."""
    from ..rules.upkeep_player_loss_counter import CAPABILITY as UPKEEP_LOSS_CAPABILITY

    if binding is None:
        from .experience_results import experience_cast_trigger_node
        experience = experience_cast_trigger_node(
            node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
        if experience is not None:
            return experience
    binding = binding or fixed_counter_trigger_binding(material_line, card_name=card_name)
    if binding is None:
        return None
    from .fixed_effect_payment_templates import is_optional_resolution_payment
    optional_match = None if is_optional_resolution_payment(binding.body) else re.fullmatch(
        r"you may (?P<body>(?!pay\b).+)", binding.body, re.IGNORECASE,
    )
    body = optional_match.group("body") if optional_match is not None else binding.body
    admitted = _admitted_counter_trigger_result(
        binding, body, card_name=card_name, effect_template=effect_template, optional=optional_match is not None,
    )
    if admitted is None:
        return None
    effects, target_schema, body_mechanics, requires_current_ability, optional_public = admitted
    if optional_match is not None:
        if len(effects) != 1 or effects[0].get("op") not in _COUNTER_PLACEMENT_OPERATIONS:
            return None
        effects = ({"op": OPTIONAL_COUNTER_PLACEMENT_OPERATION, "player": "$controller", "effect": effects[0]},)
        trigger_mechanic = OPTIONAL_FIXED_COUNTER_EVENT_TRIGGER_MECHANIC
        template_id = f"{binding.template_id.removesuffix('-v1')}-optional-v1"
    else:
        trigger_mechanic = FIXED_COUNTER_EVENT_TRIGGER_MECHANIC
        template_id = binding.template_id
    mechanics = ("cr-603-handling-triggered-abilities", trigger_mechanic, *binding.event_mechanics, *body_mechanics)
    reward_capabilities = ()
    if effects and "end_step_reward_counter_threshold" in effects[-1]:
        from ..rules.resolution_condition_shapes import resolution_condition_node_capabilities
        reward_capabilities = resolution_condition_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    from ..rules.rottenmouth_viper import BLIGHT_PUNISHER_DEPENDENCIES, uses_blight_punisher
    blight_punisher_caps = BLIGHT_PUNISHER_DEPENDENCIES if any(uses_blight_punisher(e) for e in effects) else ()
    explicit_capabilities = (
        *optional_public,
        *reward_capabilities,
        *blight_punisher_caps,
        *(('counter.producer.fixed_public_source_event',) if 'fixed-public-event-source-counter' in body_mechanics else ()),
        *(('counter.producer.fixed_public_target_event',) if 'fixed-public-event-target-counter' in body_mechanics else ()),
        *binding.explicit_capabilities,
    )
    # Build node via shared helper; add upkeep loss coverage only if present in resolved capabilities.
    node = _lower_trigger_node(
        node_id=node_id, line=line, span=span, binding=binding, template_id=template_id,
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        explicit_capabilities=explicit_capabilities,
        runtime_coverage=_event_runtime_coverage(binding, current_ability=requires_current_ability),
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        reason="fixed counter event trigger lacks a trusted capability closure",
    )
    if UPKEEP_LOSS_CAPABILITY in node.capability_dependencies:
        return replace(node, runtime_coverage=(*node.runtime_coverage, SCHEDULED_PLAYER_DEPARTURE_COVERAGE))
    return node


def _controlled_goad_node(*, node_id, line, material_line, span, card_name,
                          capability_registry, capability_profile, residuals):
    if "goaded" not in material_line:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.temporary_declaration_restrictions import goad_trigger_parts
    from .gated_node import build_gated_triggered_node

    attack = material_line == (
        "Whenever one or more goaded creatures attack, put a +1/+1 counter on target creature you control."
    )
    source = rf"(?:this creature|{SourceReferenceSpec(card_name).regex_pattern})"
    if not attack and not re.fullmatch(
        rf"When {source} enters, choose target creature an opponent controls\. "
        rf"{source} and that creature are goaded for as long as you control {source}\."
        r"(?: \(They attack each combat if able and attack a player other than you if able\.\))?",
        material_line, re.I,
    ):
        return None
    template, event, condition, schema, effect, caps = goad_trigger_parts(attack)
    coverage = (CURRENT_ABILITY_FRAGMENT_COVERAGE,) + (("one_or_more_event_batch",) if attack else ())
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=caps,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=event,
        reason="Goad requires the declaration, duration, grouping and target owners.",
        template_id=template, event_condition=condition, target_schema=schema,
        effects=(effect,), mechanics=("cr-603-handling-triggered-abilities",),
        runtime_coverage=coverage,
    )


def _early_trigger_node(*, material_line, **kwargs):
    from .early_typed_event_nodes import early_typed_event_node

    if "are goaded for as long as" in material_line or material_line.startswith("Whenever one or more goaded creatures attack,"):
        node = _controlled_goad_node(material_line=material_line, **kwargs)
        if node is not None:
            return node
    if "prowl cost was paid" in material_line.casefold():
        from .prowl_paid_etb_templates import prowl_paid_etb_trigger_node
        if node := prowl_paid_etb_trigger_node(
            material_line=material_line, trusted_mechanics=frozenset(), **kwargs
        ):
            return node
    if "attacks one or more of your opponents" in material_line.casefold():
        if node := _opponent_attack_treasure_node(material_line=material_line, **kwargs):
            return node
    if "without being played" in material_line.casefold():
        if node := _unplayed_opponent_land_entry_node(material_line=material_line, **kwargs):
            return node
    folded = material_line.casefold()
    if "planeswalker you control enters" in folded and "loyalty counter" in folded:
        if node := _pw_entry_loyalty_node(material_line=material_line, **kwargs):
            return node
    if "reveal the top" in folded and "into your hand" in folded and "into your graveyard" in folded:
        if node := _reveal_top_split_node(material_line=material_line, **kwargs):
            return node
    if "look at the top" in folded and "back on top of your library" in folded and "into your graveyard" in folded:
        if node := _etb_look_top_keep_one_mill_rest_node(material_line=material_line, **kwargs):
            return node
    if "mill " in folded and "from among the cards milled this way into your hand" in folded:
        if node := _etb_mill_return_type_or_counter_node(material_line=material_line, **kwargs):
            return node
    if "each opponent sacrifices" in folded and "unless" in folded and "pay {" in folded:
        if node := _etb_opp_sac_pay_node(material_line=material_line, **kwargs):
            return node
    if ("reveals their hand" in folded and "exile that card" in folded) or ("leaves the battlefield" in folded and "return the exiled card to its owner's hand" in folded):
        if node := _etb_hand_exile_ltb_node(material_line=material_line, **kwargs):
            return node
    if "for each kind of counter on target permanent" in folded and "or remove one from it" in folded:
        if node := _etb_each_kind_counter_adjust_node(material_line=material_line, **kwargs):
            return node
    if "sacrifice it unless you discard" in folded and "at random" in folded:
        if node := _etb_sacrifice_unless_random_discard_node(material_line=material_line, **kwargs):
            return node
    if "becomes blocked" in folded and "beyond the first" in folded:
        if node := _blocked_shrink_beyond_first_node(material_line=material_line, **kwargs):
            return node
    if "any player may sacrifice a land" in folded and "on top of its owner's library" in folded:
        if node := _etb_any_player_sac_land_node(material_line=material_line, **kwargs):
            return node
    if "each player may discard a card" in folded and "basic land card, reveal it, put it into their hand, then shuffle" in folded:
        from .etb_each_may_discard_search_basic_templates import etb_each_may_discard_search_basic_node
        if node := etb_each_may_discard_search_basic_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "destroy the creature with the least power" in folded:
        if node := _upkeep_destroy_least_power_node(material_line=material_line, **kwargs):
            return node
    if "at the beginning of your upkeep, you may put a feather counter on target creature" in folded and "base power and toughness 3/1 and has flying" in folded:
        if node := _upkeep_counter_set_pt_keyword_node(material_line=material_line, **kwargs):
            return node
    if "at the beginning of your upkeep, each player mills three cards" in folded and "exile a creature card from among the cards milled this way" in folded and "becomes a copy of that card, except it has this ability" in folded:
        if node := _upkeep_each_mill_exile_copy_node(material_line=material_line, **kwargs):
            return node
    if "at the beginning of your end step, each opponent dealt combat damage this game by a creature named" in folded:
        from .end_step_combat_name_life_loss_templates import end_step_combat_name_life_loss_node
        if node := end_step_combat_name_life_loss_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "at the beginning of each end step, if" in folded and "dealt damage to an opponent this turn" in folded:
        from .end_step_damaged_opponent_counter_templates import end_step_damaged_opponent_counter_node
        if node := end_step_damaged_opponent_counter_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "tap those creatures" in folded and "damage to each creature" in folded:
        from .etb_damage_and_tap_matching_templates import etb_damage_and_tap_matching_node
        if node := etb_damage_and_tap_matching_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "dies, you may distribute a number of" in folded and "counters equal to the number of" in folded:
        from .dies_distribute_source_counters_templates import dies_distribute_source_counters_node
        if node := dies_distribute_source_counters_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "card_name", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "when this creature dies, create " in folded and (
        "you may put an aura card from your hand and/or graveyard onto the battlefield attached to it" in folded
        or "at the beginning of your upkeep, sacrifice this token and return target card named " in folded
    ):
        from .dies_create_token_triggers_templates import dies_create_token_triggers_node
        if node := dies_create_token_triggers_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "card_name", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "in your graveyard" in folded and "roll a " in folded and "die" in folded:
        from .graveyard_upkeep_die_roll_templates import graveyard_upkeep_die_roll_node
        if node := graveyard_upkeep_die_roll_node(material_line=material_line, **kwargs):
            return node
    if "attacking or blocking alone" in folded:
        if node := _alone_combat_death_exile_node(material_line=material_line, **kwargs):
            return node
    if "dies or deals combat damage to a player" in folded:
        from ..rules.nontoken_subtype_death_or_damage import CORE_MECHANICS as NSDD_CORE_MECHS
        from .nontoken_subtype_death_or_damage_templates import nontoken_subtype_death_or_damage_node
        if node := nontoken_subtype_death_or_damage_node(
            material_line=material_line, trusted_mechanics=frozenset(NSDD_CORE_MECHS), source_is_permanent=True, **kwargs
        ):
            return node
    if "at the beginning of your next upkeep" in folded and "when this creature dies" in folded:
        if node := _self_death_next_upkeep_node(material_line=material_line, **kwargs):
            return node
    if (
        ("each opponent creates" in folded and "can't block" in folded)
        or "creatures in your party" in folded
    ):
        if node := _etb_each_opponent_effect_node(material_line=material_line, **kwargs):
            return node
    if "this creature enters or attacks" in folded:
        if node := _etb_or_attack_triggers_node(material_line=material_line, **kwargs):
            return node
    if "exiled with this creature to its owner's hand" in folded:
        from .attack_return_linked_exile_templates import attack_return_linked_exile_node
        if node := attack_return_linked_exile_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "madness cost was paid" in folded:
        from .etb_if_madness_paid_return_gy_templates import etb_if_madness_paid_return_gy_node
        if node := etb_if_madness_paid_return_gy_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "card_name", "source_is_permanent", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "each creature that convoked it" in folded:
        from .etb_counter_on_convoke_payers_templates import etb_counter_on_convoke_payers_node
        if node := etb_counter_on_convoke_payers_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "each of any number of target" in folded and "counter on each of any number of target" in folded:
        from .etb_grouped_target_counters_templates import etb_grouped_target_counters_node
        if node := etb_grouped_target_counters_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if "divided as you choose among up to x target creatures, where x is its power" in folded:
        from .etb_divided_damage_per_controller_power_templates import etb_divided_damage_node
        if node := etb_divided_damage_node(
            material_line=material_line,
            **{k: v for k, v in kwargs.items() if k in {"node_id", "line", "span", "capability_registry", "capability_profile", "residuals"}},
        ):
            return node
    if (
        "at the beginning of combat on your turn" in folded
        and "choose an opponent at random" in folded
        and "attacks that player this combat if able" in folded
    ):
        if node := _begin_combat_random_opponent_must_attack_node(material_line=material_line, **kwargs):
            return node


def _begin_combat_random_opponent_must_attack_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused,
):
    normalized = " ".join(material_line.casefold().split()).removesuffix(".")
    if normalized != (
        "at the beginning of combat on your turn, choose an opponent at random. "
        "this creature attacks that player this combat if able"
    ):
        return None
    from ..rules.condition_schema_common import controller_step_condition
    from ..semantic_runtime.static_control_04_runtime import RUHAN_CAPABILITY, RUHAN_OP

    mechanics = ("cr-400-7", "cr-507-1", "cr-508-1d", "cr-603-2")
    compiled = (
        "begin-combat-random-opponent-must-attack-v1",
        ({"op": RUHAN_OP, "p2_b4_60_version": 1, "player": "$controller"},),
        None,
        mechanics,
    )
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="step.begin",
        event_condition=controller_step_condition("beginning_combat"),
        compiled=compiled, dependencies=(RUHAN_CAPABILITY,),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Begin-combat random opponent attack requirement requires its trusted runtime",
    )


def _etb_each_opponent_effect_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_each_opponent_effect import (
        OPPONENT_TOKEN_DEPENDENCIES,
        PARTY_DRAIN_DEPENDENCIES,
        TEMPLATE_OPPONENT_TOKEN,
        compile_etb_each_opponent_template,
    )
    compiled = compile_etb_each_opponent_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    deps = OPPONENT_TOKEN_DEPENDENCIES if compiled[0] == TEMPLATE_OPPONENT_TOKEN else PARTY_DRAIN_DEPENDENCIES
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=deps,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB each-opponent effect requires its trusted runtime",
    )


def _etb_or_attack_triggers_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_or_attack_triggers import (
        ACTIVE_ZONE,
        DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
        DRAW_EXILE_FORETELL_DEPENDENCIES,
        EVENT,
        EVENT_SUBSCRIPTIONS,
        compile_etb_or_attack_distinct_powers_double_strike,
        compile_etb_or_attack_draw_exile_foretell,
    )
    compiled = compile_etb_or_attack_distinct_powers_double_strike(material_line, source_is_permanent=True)
    deps = DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES
    if compiled is None:
        compiled = compile_etb_or_attack_draw_exile_foretell(material_line, source_is_permanent=True)
        deps = DRAW_EXILE_FORETELL_DEPENDENCIES
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition={"event_subscriptions": [dict(sub) for sub in EVENT_SUBSCRIPTIONS]},
        compiled=compiled, dependencies=deps,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB-or-attack trigger requires its trusted runtime",
    )


def _upkeep_counter_set_pt_keyword_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.upkeep_counter_and_mill_copy import (
        ACTIVE_ZONE,
        AVEN_DEPENDENCIES,
        AVEN_MECHANIC,
        AVEN_TEMPLATE,
        CONTROLLER_UPKEEP,
        EVENT,
        upkeep_counter_set_pt_keyword_effect,
        upkeep_counter_set_pt_keyword_target_schema,
    )
    del material_line
    compiled = (
        AVEN_TEMPLATE,
        (upkeep_counter_set_pt_keyword_effect(),),
        upkeep_counter_set_pt_keyword_target_schema(),
        (AVEN_MECHANIC,),
    )
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=CONTROLLER_UPKEEP, compiled=compiled, dependencies=AVEN_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Upkeep counter set P/T and keyword requires its trusted runtime",
    )


def _upkeep_each_mill_exile_copy_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.upkeep_counter_and_mill_copy import (
        ACTIVE_ZONE,
        CONTROLLER_UPKEEP,
        EVENT,
        SHADOW_KIN_DEPENDENCIES,
        SHADOW_KIN_MECHANIC,
        SHADOW_KIN_TEMPLATE,
        upkeep_each_mill_exile_copy_effect,
    )
    del material_line
    compiled = (
        SHADOW_KIN_TEMPLATE,
        (upkeep_each_mill_exile_copy_effect(),),
        None,
        (SHADOW_KIN_MECHANIC,),
    )
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=CONTROLLER_UPKEEP, compiled=compiled, dependencies=SHADOW_KIN_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Upkeep each-player mill exile copy requires its trusted runtime",
    )


def _build_simple_trigger_node(
    *, node_id: str, line: str, span: SourceSpan, active_zone: str, event: str,
    event_condition: Mapping[str, Any] | None, compiled: Any, dependencies: Sequence[str],
    runtime_coverage: Sequence[str] = (), capability_registry: CapabilityRegistry | None,
    capability_profile: str, residuals: list[OracleResidual], reason: str,
) -> OracleNode:
    template_id, effects, target_schema, mechanics = compiled
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=frozenset(mechanics), capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=tuple(dependencies),
    )
    residual_ids = gate.blocked_residuals(residuals, text=line, span=span, reason=reason)
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone=active_zone, event=event, event_condition=event_condition,
        lowerable=True, exact=not residual_ids, template_id=template_id,
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        runtime_coverage=tuple(runtime_coverage), residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


def _pw_entry_loyalty_node(*, node_id, line, material_line, span, card_name, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.planeswalker_entry_loyalty_counter import (
        ACTIVE_ZONE, DEPENDENCIES, EVENT, REQUIRED_COVERAGE, planeswalker_entry_loyalty_condition,
    )
    from .planeswalker_entry_loyalty_counter_templates import planeswalker_entry_loyalty_template
    compiled = planeswalker_entry_loyalty_template(material_line, source_name=card_name, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=planeswalker_entry_loyalty_condition(), compiled=compiled, dependencies=DEPENDENCIES,
        runtime_coverage=tuple(sorted(REQUIRED_COVERAGE)),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Planeswalker entry loyalty counter movement requires its trusted runtime",
    )


def _reveal_top_split_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.reveal_top_split_hand_graveyard import DEPENDENCIES
    from .reveal_top_split_hand_graveyard_templates import reveal_top_split_hand_graveyard_template
    compiled = reveal_top_split_hand_graveyard_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Reveal-top split to hand/graveyard requires its trusted runtime",
    )


def _etb_look_top_keep_one_mill_rest_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_look_top_keep_one_mill_rest import DEPENDENCIES
    from .etb_look_top_keep_one_mill_rest_templates import etb_look_top_keep_one_mill_rest_template
    compiled = etb_look_top_keep_one_mill_rest_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB private look-top keep-one mill-rest requires its trusted runtime",
    )


def _etb_mill_return_type_or_counter_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_mill_return_type_or_counter import DEPENDENCIES
    from .etb_mill_return_type_or_counter_templates import etb_mill_return_type_or_counter_template
    compiled = etb_mill_return_type_or_counter_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB mill-return-type-or-counter requires its trusted runtime",
    )


def _etb_opp_sac_pay_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_opponent_sacrifice_unless_pay import DEPENDENCIES
    from .etb_opponent_sacrifice_unless_pay_templates import etb_opponent_sacrifice_unless_pay_template
    compiled = etb_opponent_sacrifice_unless_pay_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB opponent sacrifice-unless-pay requires its trusted runtime",
    ) if compiled is not None else None


def _etb_hand_exile_ltb_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_hand_exile_until_ltb import DEPENDENCIES
    from .etb_hand_exile_until_ltb_templates import etb_hand_exile_linked_template, etb_hand_exile_until_ltb_template, ltb_hand_return_linked_template
    for event, fn in (
        ("permanent.enter.self", etb_hand_exile_until_ltb_template),
        ("permanent.enter.self", etb_hand_exile_linked_template),
        ("permanent.leave.self", ltb_hand_return_linked_template),
    ):
        if (compiled := fn(material_line, source_is_permanent=True)) is not None:
            return _build_simple_trigger_node(
                node_id=node_id, line=line, span=span, active_zone="battlefield", event=event,
                event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                compiled=compiled, dependencies=DEPENDENCIES,
                capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
                reason="ETB hand exile until LTB requires its trusted runtime",
            )
    return None


def _etb_each_kind_counter_adjust_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_each_kind_counter_adjust import ACTIVE_ZONE, DEPENDENCIES, EVENT
    from .etb_each_kind_counter_adjust_templates import etb_each_kind_counter_adjust_template
    compiled = etb_each_kind_counter_adjust_template(material_line)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=None, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB each-kind counter adjustment requires its trusted runtime",
    ) if compiled is not None else None


def _etb_sacrifice_unless_random_discard_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_sacrifice_unless_random_discard import DEPENDENCIES
    from .etb_sacrifice_unless_random_discard_templates import etb_sacrifice_unless_random_discard_template
    compiled = etb_sacrifice_unless_random_discard_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition=None, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB sacrifice-unless-random-discard requires its trusted runtime",
    ) if compiled is not None else None


def _blocked_shrink_beyond_first_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.blocked_shrink_beyond_first import DEPENDENCIES, blocked_shrink_beyond_first_condition
    from .blocked_shrink_beyond_first_templates import blocked_shrink_beyond_first_template
    compiled = blocked_shrink_beyond_first_template(material_line)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="creature.becomes_blocked",
        event_condition=blocked_shrink_beyond_first_condition(), compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Blocked-beyond-first shrink requires its trusted runtime",
    ) if compiled is not None else None


def _etb_any_player_sac_land_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.etb_any_player_sac_land_top_library import DEPENDENCIES
    from .etb_any_player_sac_land_top_library_templates import etb_any_player_sac_land_top_library_template
    compiled = etb_any_player_sac_land_top_library_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="permanent.enter.self",
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"}, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="ETB any-player sacrifice land requires its trusted runtime",
    ) if compiled is not None else None


def _upkeep_destroy_least_power_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.upkeep_destroy_least_power_self_sac import CONTROLLER_UPKEEP, DEPENDENCIES
    from .upkeep_destroy_least_power_self_sac_templates import upkeep_destroy_least_power_template
    compiled = upkeep_destroy_least_power_template(material_line, source_is_permanent=True)
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone="battlefield", event="step.begin",
        event_condition=CONTROLLER_UPKEEP, compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Upkeep destroy least power requires its trusted runtime",
    ) if compiled is not None else None


def _alone_combat_death_exile_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.alone_combat_death_exile import (
        ACTIVE_ZONE, DEPENDENCIES, EVENT, alone_combat_death_event_condition,
    )
    from .alone_combat_death_exile_templates import alone_combat_death_exile_template
    compiled = alone_combat_death_exile_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition=alone_combat_death_event_condition(), compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Alone-combat death exile and investigate requires its trusted runtime",
    )


def _self_death_next_upkeep_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals, **_unused):
    from ..rules.soulbond_death_return import ACTIVE_ZONE, DEPENDENCIES, EVENT
    from .soulbond_death_return_templates import self_death_next_upkeep_return_template
    compiled = self_death_next_upkeep_return_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    return _build_simple_trigger_node(
        node_id=node_id, line=line, span=span, active_zone=ACTIVE_ZONE, event=EVENT,
        event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
        compiled=compiled, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        reason="Self-death optional next-upkeep return requires its trusted runtime",
    )


    return early_typed_event_node(material_line=material_line, **kwargs)


def _opponent_attack_treasure_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    from ..rules.opponent_attack_treasure_trigger import (
        ACTIVE_ZONE, DEPENDENCIES, EVENT, REQUIRED_COVERAGE, opponent_attack_treasure_condition,
    )
    from .opponent_attack_treasure_trigger_templates import opponent_attack_treasure_template

    compiled = opponent_attack_treasure_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=frozenset(mechanics), capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=DEPENDENCIES,
    )
    residual_ids = gate.blocked_residuals(
        residuals, text=line, span=span,
        reason="Player-attacks-opponent Treasure trigger requires its trusted runtime",
    )
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone=ACTIVE_ZONE, event=EVENT, event_condition=opponent_attack_treasure_condition(),
        lowerable=True, exact=not residual_ids, template_id=template_id,
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        runtime_coverage=tuple(sorted(REQUIRED_COVERAGE)), residual_ids=residual_ids,
        **gate.node_capabilities(),
    )


def _unplayed_opponent_land_entry_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    from ..rules.unplayed_opponent_land_entry import (
        ACTIVE_ZONE, DEPENDENCIES, EVENT, REQUIRED_COVERAGE, TRIGGER_LIMIT_DICT,
        unplayed_opponent_land_entry_condition,
    )
    from .unplayed_opponent_land_entry_templates import unplayed_opponent_land_entry_template

    compiled = unplayed_opponent_land_entry_template(material_line, source_is_permanent=True)
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    gate = dependency_gate(
        mechanics=mechanics, effects=effects, target_schema=target_schema,
        trusted_mechanics=frozenset(mechanics), capability_registry=capability_registry,
        capability_profile=capability_profile, explicit_capabilities=DEPENDENCIES,
    )
    residual_ids = gate.blocked_residuals(
        residuals, text=line, span=span,
        reason="Unplayed opponent land-entry search trigger requires its trusted runtime",
    )
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone=ACTIVE_ZONE, event=EVENT, event_condition=unplayed_opponent_land_entry_condition(),
        trigger_limit=TRIGGER_LIMIT_DICT, lowerable=True, exact=not residual_ids,
        template_id=template_id, effects=effects, target_schema=target_schema,
        mechanics=mechanics, runtime_coverage=tuple(sorted(REQUIRED_COVERAGE)),
        residual_ids=residual_ids, **gate.node_capabilities(),
    )




def _extra_trigger_closure(*, binding, effects, target_schema, mechanics, trusted_mechanics):
    from ..semantic_runtime.counter_placement_handlers import (
        TARGET_EACH_KIND_INCREMENT_MECHANIC,
        target_each_kind_increment_node_capabilities,
    )
    from .turned_face_up_effect_templates import source_turned_face_up_trigger_closure

    each_kind_caps = (
        target_each_kind_increment_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
        if len(effects) == 1 else ()
    )
    tfu_caps, tfu_mechs = source_turned_face_up_trigger_closure(
        binding=binding, effects=effects, target_schema=target_schema, mechanics=mechanics,
    )
    from ..rules.bounce_power_counters import (
        MECHANIC as BOUNCE_POWER_COUNTERS_MECHANIC,
        bounce_power_counters_node_capabilities,
    )
    bpc_caps = (
        bounce_power_counters_node_capabilities(effects, target_schema)
        if BOUNCE_POWER_COUNTERS_MECHANIC in mechanics else ()
    )
    bpc_mechs = (
        {m for m in mechanics if m in {
            BOUNCE_POWER_COUNTERS_MECHANIC, "cr-107-numbers-and-symbols", "cr-400-zones",
            "cr-608-resolving-spells-and-abilities", "return-to-owner-hand",
        }}
        if bpc_caps else set()
    )
    from ..rules.subtype_gy_return_power_life import (
        REQUIRED_MECHANICS as SUBTYPE_GY_POWER_LIFE_MECHS,
        subtype_gy_return_power_life_node_capabilities,
    )
    gy_pl_caps = (
        subtype_gy_return_power_life_node_capabilities(effects, target_schema, mechanics)
        if SUBTYPE_GY_POWER_LIFE_MECHS.issubset(mechanics) else ()
    )
    gy_pl_mechs = set(SUBTYPE_GY_POWER_LIFE_MECHS) if gy_pl_caps else set()
    from ..rules.exile_donate_source import (
        MECHANIC as EXILE_DONATE_SOURCE_MECHANIC,
        exile_donate_source_node_capabilities,
    )
    if eds_caps := exile_donate_source_node_capabilities(effects, target_schema):
        eds_mechs = frozenset(trusted_mechanics) | {
            m for m in mechanics if m in {
                EXILE_DONATE_SOURCE_MECHANIC,
                "cr-608-resolving-spells-and-abilities",
            }
        }
        return eds_caps, eds_mechs
    if (ext := _extended_trigger_closure(effects, target_schema, mechanics, trusted_mechanics)) is not None:
        return ext
    if (
        getattr(binding, "typed_effect_template_id", None) == "protected-target-damage-trigger-v1"
        and "cr-120-damage" in mechanics
        and len(effects) == 1
        and effects[0].get("op") == "damage"
        and effects[0].get("target") == "$context.stack_controller"
    ):
        return (
            ("damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki"),
            frozenset(trusted_mechanics) | {"cr-120-damage"},
        )
    from ..rules.animate_land_source_power import (
        MECHANIC as ANIMATE_LAND_POWER_MECHANIC,
        animate_land_source_power_node_capabilities,
    )
    if ANIMATE_LAND_POWER_MECHANIC in mechanics and (
        al_caps := animate_land_source_power_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return al_caps, frozenset(trusted_mechanics) | {ANIMATE_LAND_POWER_MECHANIC}
    from ..rules.temp_self_copy_exception import (
        TEMP_SELF_COPY_EXCEPTION_MECHANIC as TEMP_SELF_COPY_EXC_MECHANIC,
        temp_self_copy_exception_node_capabilities,
    )
    if TEMP_SELF_COPY_EXC_MECHANIC in mechanics and (
        tsc_caps := temp_self_copy_exception_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return tsc_caps, frozenset(trusted_mechanics) | {
            m for m in mechanics if m in {
                TEMP_SELF_COPY_EXC_MECHANIC, "cr-115-targets", "cr-707-copying-objects",
                "fixed-optional-effect-choice",
            }
        }
    from ..rules.free_hand_spell_attack import (
        MECHANIC as FREE_HAND_ATTACK_MECHANIC,
        free_hand_spell_attack_node_capabilities,
    )
    if FREE_HAND_ATTACK_MECHANIC in mechanics and (
        fha_caps := free_hand_spell_attack_node_capabilities(effects, target_schema, mechanics)
    ):
        return fha_caps, frozenset(trusted_mechanics) | {FREE_HAND_ATTACK_MECHANIC}
    from ..rules.equipped_combat_subtype_deathtouch import (
        ATTACK_BLOCK_MECHANIC as EQUIPPED_SUBTYPE_DT_MECHANIC,
        equipped_subtype_deathtouch_node_capabilities,
    )
    if EQUIPPED_SUBTYPE_DT_MECHANIC in mechanics and (
        esd_caps := equipped_subtype_deathtouch_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return esd_caps, frozenset(trusted_mechanics) | {EQUIPPED_SUBTYPE_DT_MECHANIC}
    from ..rules.equipped_combat_damage_effects import (
        CONNIVE_X_MECHANIC as EQUIPPED_CONNIVE_X_MECH,
        GY_CAST_MECHANIC as EQUIPPED_GY_CAST_MECH,
        equipped_connive_x_node_capabilities,
        equipped_gy_cast_node_capabilities,
    )
    if EQUIPPED_CONNIVE_X_MECH in mechanics and (
        ecx_caps := equipped_connive_x_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return ecx_caps, frozenset(trusted_mechanics) | {EQUIPPED_CONNIVE_X_MECH}
    if EQUIPPED_GY_CAST_MECH in mechanics and (
        egc_caps := equipped_gy_cast_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return egc_caps, frozenset(trusted_mechanics) | {EQUIPPED_GY_CAST_MECH}
    from ..rules.combat_damage_remove_time_counters import (
        MECHANIC as CDRTC_MECH,
        combat_damage_remove_time_counters_node_capabilities,
    )
    if CDRTC_MECH in mechanics and (
        cdrtc_caps := combat_damage_remove_time_counters_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    ):
        return cdrtc_caps, frozenset(trusted_mechanics) | {CDRTC_MECH, "cr-702-62-suspend"}
    from ..rules.backup_attack_triggers import (
        COPY_MODIFIED_MECHANIC as BACKUP_COPY_MOD_MECHANIC,
        LOOK_TOP_POWER_MECHANIC as BACKUP_LOOK_TOP_MECHANIC,
        REANIMATE_MECHANIC as BACKUP_REANIMATE_MECHANIC,
        attack_copy_modified_node_capabilities,
        attack_look_top_power_node_capabilities,
        attack_reanimate_nonland_node_capabilities,
    )
    if BACKUP_REANIMATE_MECHANIC in mechanics and (
        br_caps := attack_reanimate_nonland_node_capabilities(effects, target_schema, mechanics)
    ):
        return br_caps, frozenset(trusted_mechanics) | {BACKUP_REANIMATE_MECHANIC}
    if BACKUP_COPY_MOD_MECHANIC in mechanics and (
        bc_caps := attack_copy_modified_node_capabilities(effects, target_schema, mechanics)
    ):
        return bc_caps, frozenset(trusted_mechanics) | {
            m for m in mechanics if m in {
                BACKUP_COPY_MOD_MECHANIC, "cr-508-1", "cr-508-4", "cr-603-7", "cr-700-9", "cr-707-2",
            }
        }
    if BACKUP_LOOK_TOP_MECHANIC in mechanics and (
        bl_caps := attack_look_top_power_node_capabilities(effects, target_schema, mechanics)
    ):
        return bl_caps, frozenset(trusted_mechanics) | {
            m for m in mechanics if m in {
                BACKUP_LOOK_TOP_MECHANIC, "cr-107-numbers-and-symbols", "cr-202-3-mana-value",
                "cr-401-4-bottom-random-order", "cr-701-13-look-at-top",
            }
        }
    extra_mechs = (
        frozenset(trusted_mechanics) | tfu_mechs | bpc_mechs | gy_pl_mechs
        | ({TARGET_EACH_KIND_INCREMENT_MECHANIC} if each_kind_caps else set())
    )
    return (*each_kind_caps, *tfu_caps, *bpc_caps, *gy_pl_caps), extra_mechs if (tfu_mechs or bpc_mechs or gy_pl_mechs or each_kind_caps) else trusted_mechanics


def fixed_typed_event_effect_trigger_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str,
    trusted_mechanics: frozenset[str],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    effect_template: Callable[..., tuple[
        str | None,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]],
    binding: FixedCounterTriggerBinding | None = None,
) -> OracleNode | None:
    """Compose one closed event binding with one reviewed typed effect body."""
    early = _early_trigger_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )
    if early is not None:
        return early
    counter_node = fixed_counter_event_trigger_node(
        node_id=node_id, line=line, material_line=material_line, span=span, card_name=card_name,
        trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        effect_template=effect_template, binding=binding,
    )
    if counter_node is not None:
        return counter_node

    binding = binding or fixed_counter_trigger_binding(material_line, card_name=card_name)
    if binding is None:
        return _extended_self_entry_node(
            node_id=node_id, line=line, material_line=material_line, span=span,
            card_name=card_name, trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry, capability_profile=capability_profile,
            residuals=residuals,
        )
    from ..rules.grouped_graveyard_departure import COVERAGE as GROUPED_GRAVEYARD_DEPARTURE_COVERAGE
    from .grouped_graveyard_departure import grouped_graveyard_departure_result

    departure_result = grouped_graveyard_departure_result(binding)
    allocation = fixed_announced_damage_template(
        binding.body, card_name=card_name,
        allow_source_pronoun=binding.variant in {"source_attacks", "source_enters_or_attacks"},
    )
    if departure_result is not None:
        effects, mechanics, _ = departure_result
        binding = replace(binding, event=FixedCounterTriggerEvent.CARD_LEAVE_GRAVEYARD_LOOKBACK)
        compiled = binding.typed_effect_template_id, effects, None, mechanics
        requires_current_ability = True
    elif allocation is not None:
        compiled, requires_current_ability = allocation, False
    else:
        compiled, requires_current_ability = _binding_effect_template(
            binding, binding.body, card_name=card_name, effect_template=effect_template,
        )
    template, effects, target_schema, body_mechanics = compiled
    from .attack_event_results import refine_equipped_first_combat_binding
    from .event_outcome_templates import refine_combat_damage_outcome_binding
    from ..rules.departure_counter_copy import DEPARTURE_MUTAGEN_TEMPLATE

    binding, combat_dealer_ability = refine_combat_damage_outcome_binding(
        refine_equipped_first_combat_binding(binding, template), template,
    )
    if (
        template is None
        or (not effects and FIXED_NONREPEATING_MODAL_MECHANIC not in body_mechanics)
        or (_COUNTER_PLACEMENT_OPERATIONS.intersection(_nested_operations(effects))
            and not trigger_result_templates.accepts_counter_bearing_event_result(
                binding, template, effects, target_schema, body_mechanics,
                grouped_departure=departure_result is not None))
    ):
        return None
    from .fixed_resolution_characteristic_queries import SOURCE_ATTACK_SET

    # Keep the result-family tag in runtime coverage so the exact query is rechecked.
    attack_set_owners = ()
    if template == SOURCE_ATTACK_SET:
        from ..rules.fixed_resolution_characteristic_shapes import source_attack_set_dependencies

        attack_set_owners = source_attack_set_dependencies(effects, target_schema, body_mechanics)
        if not attack_set_owners:
            return None
    mechanics = (
        "cr-603-handling-triggered-abilities", FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC,
        *binding.event_mechanics, *body_mechanics,
    )
    clash_dependencies = ()
    if template in {"defending-player-clash-v1", "clash-win-draw-bounded-hand-cast-v1"}:
        from ..rules.clash import CLASH_CAPABILITY
        clash_dependencies = (CLASH_CAPABILITY, "trigger.event.normalized_public_action",
                              "trigger.effect.fixed_event", "trigger.placement.apnap")
        if binding.variant == "controller_wins_clash":
            from ..bounded_hand_cast_model import BOUNDED_HAND_CAST_CAPABILITY
            clash_dependencies += ("zone.draw.library_to_hand", BOUNDED_HAND_CAST_CAPABILITY)
    goad_scope = ()
    if binding.variant == "controller_attack_batch":
        from .goad_templates import opposing_goad_block_clause

        if opposing_goad_block_clause(binding):
            from ..rules.goad_capability_shapes import OPPOSING_GOAD_BLOCK, goad_block_target
            from ..targets import OPPOSING_CONTROLLER_RELATION

            if not goad_block_target(effects, target_schema, "opponent"):
                return None
            target_schema = {**target_schema, "controller_relation": OPPOSING_CONTROLLER_RELATION}
            goad_scope = (OPPOSING_GOAD_BLOCK,)
    runtime_coverage = (
        *goad_scope,
        *((SOURCE_ATTACK_SET,) if attack_set_owners else ()),
        *_event_runtime_coverage(
            binding, effect_mechanics=body_mechanics, result_template_id=template,
            current_ability=(
                departure_result is not None or combat_dealer_ability or template == DEPARTURE_MUTAGEN_TEMPLATE
                or binding.variant == _OPPONENT_CREATURE_NONDECLARATION_TAP_VARIANT
                or fixed_typed_result_requires_current_ability(binding, template, requires_current_ability)
            ),
        ),
        *((GROUPED_GRAVEYARD_DEPARTURE_COVERAGE,) if departure_result is not None else ()),
        *((SCHEDULED_PLAYER_DEPARTURE_COVERAGE,) if SCHEDULED_PLAYER_MECHANIC in body_mechanics else ()),
    )
    extra_trigger_caps, extra_trusted_mechs = _extra_trigger_closure(
        binding=binding, effects=effects, target_schema=target_schema,
        mechanics=mechanics, trusted_mechanics=trusted_mechanics,
    )
    return _lower_trigger_node(
        node_id=node_id, line=line, span=span, binding=binding, template_id=binding.typed_effect_template_id,
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        explicit_capabilities=(
            *binding.explicit_capabilities,
            *attack_set_owners,
            *clash_dependencies,
            *extra_trigger_caps,
            *(departure_result[2] if departure_result is not None else ()),
            *ring_damage_trigger_node_dependencies(effects),
        ),
        runtime_coverage=runtime_coverage,
        trusted_mechanics=extra_trusted_mechs,
        capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals,
        reason="fixed typed event-effect trigger lacks a trusted capability closure",
    )


__all__ = [
    "FIXED_COUNTER_EVENT_TRIGGER_MECHANIC",
    "FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS",
    "FIXED_TYPED_EVENT_EFFECT_TRIGGER_MECHANIC",
    "FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS",
    "FIXED_SPELL_CAST_CHARACTERISTIC_MECHANIC",
    "FIXED_PUBLIC_STATE_INTERVENING_CAPABILITY",
    "OPTIONAL_COUNTER_PLACEMENT_OPERATION",
    "OPTIONAL_FIXED_COUNTER_EVENT_TRIGGER_MECHANIC",
    "MULTI_EVENT_BINDING_CLOSURE_VARIANTS",
    "PUBLIC_ACTION_EVENT_BINDING_CLOSURE_VARIANTS",
    "FixedCounterTriggerBinding",
    "FixedCounterTriggerEvent",
    "FixedCounterZoneController",
    "FixedCounterZoneSubject",
    "FixedSpellCastController",
    "FixedSpellCastCharacteristicKind",
    "FixedSpellCastCharacteristicQuery",
    "FixedSpellCastCharacteristicTerm",
    "FixedSpellCastQuality",
    "FixedSpellCastOrigin",
    "FixedSpellCastSubject",
    "FixedSpellCastTurnRelation",
    "fixed_counter_event_trigger_node",
    "fixed_counter_trigger_binding",
    "fixed_typed_event_effect_trigger_node",
]
