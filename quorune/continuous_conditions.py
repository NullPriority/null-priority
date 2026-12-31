from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Mapping

from .characteristic_fragments import (
    CharacteristicFragmentError,
    CharacteristicQuantitySpec,
)
from .counter_names import CounterStateError, normalized_counter_name
from .object_predicate import ObjectQueryError, ObjectQuerySpec
from .public_characteristic_aggregate_model import (
    CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec,
)


class FixedPublicStateConditionError(ValueError):
    """A fixed public-state continuous-effect condition is malformed."""


@dataclass(frozen=True, slots=True)
class OwnerRelativeConditionSource:
    """CR 109.5: a nonbattlefield card's static 'you' refers to its owner."""
    source: Any

    @property
    def controller(self):
        return self.source.owner

    # These fields are queried on every pass over graveyard sources.
    @property
    def oracle_id(self):
        return self.source.oracle_id

    @property
    def object_id(self):
        return self.source.object_id

    @property
    def zone(self):
        return self.source.zone

    @property
    def annotations(self):
        return self.source.annotations

    def __getattr__(self, field):
        return getattr(self.source, field)


FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID = (
    "continuous.characteristics.fixed-public-state.v1"
)
FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID = (
    "continuous.characteristics.fixed-public-state.v2"
)
FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID = (
    "continuous.ability.fixed_public_state_grant"
)
GRAVEYARD_TYPED_GRANT_CAPABILITY_ID = 'continuous.ability.graveyard_typed_grant'
GRAVEYARD_QUERY_GRANT_HANDLER_ID = 'continuous.ability.graveyard-query-grant.v1'
GRAVEYARD_CONDITIONAL_GRANT_HANDLER_ID = 'continuous.ability.graveyard-public-state-grant.v2'
FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD = (
    "fixed_public_state_condition"
)
FIXED_PUBLIC_STATE_INTERVENING_COVERAGE = (
    "fixed_public_state_intervening_condition"
)


class FixedPublicStateConditionKind(StrEnum):
    PUBLIC_POWER_AGGREGATE_AT_LEAST = "public_power_aggregate_at_least"
    HISTORY_COUNT_AT_LEAST='history_count_at_least'
    HISTORY_COUNT_AT_MOST='history_count_at_most'
    ALL = 'all'
    ANY = 'any'
    CONTROLLER_TURN = "controller_turn"
    OTHER_TURN = "other_turn"
    CONTROLLER_GRAVEYARD_CARD_COUNT_AT_LEAST = (
        "controller_graveyard_card_count_at_least"
    )
    CONTROLLER_HAND_COUNT_AT_LEAST = "controller_hand_count_at_least"
    CONTROLLER_HAND_COUNT_AT_MOST = "controller_hand_count_at_most"
    ANY_PLAYER_HAND_COUNT_AT_MOST = "any_player_hand_count_at_most"
    CONTROLLER_DRAW_COUNT_AT_LEAST = "controller_draw_count_at_least"
    CONTROLLER_SPELL_CAST_COUNT_AT_LEAST = (
        "controller_spell_cast_count_at_least"
    )
    CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST = (
        "controller_noncreature_spell_cast_count_at_least"
    )
    CONTROLLER_INSTANT_SORCERY_CAST_COUNT_AT_LEAST = (
        "controller_instant_sorcery_cast_count_at_least"
    )
    CONTROLLER_LIFE_AT_LEAST = "controller_life_at_least"
    CONTROLLER_LIFE_AT_MOST = "controller_life_at_most"
    OPPONENT_LIFE_AT_MOST = "opponent_life_at_most"
    CONTROLLER_MORE_LIFE_THAN_OPPONENT = "controller_more_life_than_opponent"
    OPPONENT_POISON_COUNTER_AT_LEAST = "opponent_poison_counter_at_least"
    CONTROLLER_IS_MONARCH = "controller_is_monarch"
    CONTROLLER_HAS_CITYS_BLESSING = 'controller_has_citys_blessing'
    CONTROLLER_MAX_SPEED = "controller_max_speed"
    SOURCE_ENTERED_THIS_TURN = "source_entered_this_turn"
    SOURCE_ENTERED_BEFORE_THIS_TURN = "source_entered_before_this_turn"
    SOURCE_COUNTER_AT_LEAST = "source_counter_at_least"
    SOURCE_COUNTER_AT_MOST = "source_counter_at_most"
    SOURCE_TOTAL_COUNTERS_AT_LEAST = "source_total_counters_at_least"
    SOURCE_MATCHES_QUERY = "source_matches_query"
    ATTACHED_MATCHES_QUERY = "attached_matches_query"
    QUERY_COUNT_AT_LEAST = "query_count_at_least"
    QUERY_COUNT_AT_MOST = "query_count_at_most"
    PUBLIC_FACT_AT_LEAST = "public_fact_at_least"
    CONTROLLER_CREATURE_NUMERIC_EXISTS = "controller_creature_numeric_exists"


class FixedPublicStateFact(StrEnum):
    CONTROLLER_LARGEST_CREATURE_TYPE_GROUP = "controller_largest_creature_type_group"
    CONTROLLER_UNLOCKED_ROOM_DOORS = "controller_unlocked_room_doors"
    OPPONENT_HAS_GREATER_METRIC = 'opponent_has_greater_metric'
    OPPONENT_CREATURE_COUNT_MAXIMUM = "opponent_creature_count_maximum"
    OPPONENT_LAND_COUNT_MAXIMUM = "opponent_land_count_maximum"
    UNIQUE_PLAYER_MAXIMUM = 'unique_player_maximum'
    CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT = "controls_a_greatest_mana_value_artifact"
    CONTROLS_A_GREATEST_POWER_CREATURE = "controls_a_greatest_power_creature"
    CONTROLS_EACH_GREATEST_POWER_CREATURE = "controls_each_greatest_power_creature"
    FIRST_COMBAT_BEFORE_ATTACKERS = "first_combat_before_attackers"
    FIRST_COMBAT_BEFORE_BLOCKERS = "first_combat_before_blockers"
    FIRST_COMBAT_BEFORE_DAMAGE = "first_combat_before_damage"
    FIRST_COMBAT_BEFORE_END = "first_combat_before_end"
    FIRST_COMBAT_BEFORE_COMBAT = "first_combat_before_combat"
    FIRST_COMBAT_AFTER_ATTACKERS = "first_combat_after_attackers"
    FIRST_COMBAT_AFTER_BLOCKERS = "first_combat_after_blockers"
    FIRST_COMBAT_AFTER_DAMAGE = "first_combat_after_damage"
    FIRST_COMBAT_AFTER_END = "first_combat_after_end"
    FIRST_COMBAT_AFTER_COMBAT = "first_combat_after_combat"
    CURRENT_COMBAT_BEFORE_ATTACKERS = "current_combat_before_attackers"
    CURRENT_COMBAT_BEFORE_DAMAGE = "current_combat_before_damage"
    CURRENT_COMBAT_BEFORE_END = "current_combat_before_end"
    CURRENT_COMBAT_AFTER_ATTACKERS = "current_combat_after_attackers"
    CURRENT_COMBAT_AFTER_DAMAGE = "current_combat_after_damage"
    OWN_COMBAT_BEFORE_ATTACKERS = "own_combat_before_attackers"
    OWN_COMBAT_BEFORE_BLOCKERS = "own_combat_before_blockers"
    OWN_COMBAT_BEFORE_DAMAGE = "own_combat_before_damage"
    OWN_COMBAT_BEFORE_END = "own_combat_before_end"
    OWN_COMBAT_AFTER_ATTACKERS = "own_combat_after_attackers"
    OWN_COMBAT_AFTER_BLOCKERS = "own_combat_after_blockers"
    OWN_COMBAT_AFTER_DAMAGE = "own_combat_after_damage"
    CURRENT_COMBAT = "current_combat"
    CURRENT_COMBAT_BEFORE_BLOCKERS = "current_combat_before_blockers"
    CURRENT_COMBAT_AFTER_BLOCKERS = "current_combat_after_blockers"
    CURRENT_DECLARE_BLOCKERS_STEP = "current_declare_blockers_step"
    CONTROLLER_COMPLETED_A_DUNGEON = "controller_completed_a_dungeon"
    CONTROLLER_HAS_NOT_COMPLETED_NAMED_DUNGEON = "controller_has_not_completed_named_dungeon"
    CONTROLLER_HAS_THE_INITIATIVE = "controller_has_the_initiative"
    CONTROLLER_HAS_ENDURING_STORY = "controller_has_enduring_story"
    SOURCE_RENOWNED = 'source_renowned'
    SOURCE_JESKAI_TEMUR_TEMUR_CHOSEN = 'source_jeskai_temur_temur_chosen'
    SOURCE_PAID_IMPENDING_WITH_TIME_COUNTER = "source_paid_impending_with_time_counter"
    CONTROLLER_LANDS_ENTERED_THIS_TURN='controller_lands_entered_this_turn'
    OPPONENT_HAND_EMPTY = 'opponent_hand_empty'
    OPPONENT_OWNS_EXILED_CARD = 'opponent_owns_exiled_card'
    CONTROLLER_OWNS_EXILED_CARD = 'controller_owns_exiled_card'
    CONTROLLER_LIBRARY_EMPTY = "controller_library_empty"
    ANY_LIBRARY_COUNT_AT_MOST = 'any_library_count_at_most'
    ANY_GRAVEYARD_COUNT_AT_LEAST = "any_graveyard_count_at_least"
    OPPONENT_GRAVEYARD_COUNT_AT_LEAST = "opponent_graveyard_count_at_least"
    CONTROLLER_CONTROLS_OWN_COMMANDER = 'controller_controls_own_commander'
    CONTROLLER_LACKS_RING_BEARER = 'controller_lacks_ring_bearer'
    PERMANENT_COLOR_IS_MOST_COMMON = 'permanent_color_is_most_common'
    CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES = (
        "controller_graveyard_distinct_card_types"
    )
    CONTROLLER_GRAVEYARD_DISTINCT_MANA_VALUES = (
        "controller_graveyard_distinct_mana_values"
    )
    CONTROLLER_GRAVEYARD_HAS_INSTANT_AND_SORCERY = (
        "controller_graveyard_has_instant_and_sorcery"
    )
    CONTROLLER_NONLAND_PERMANENTS_ENTERED_THIS_TURN = (
        "controller_nonland_permanents_entered_this_turn"
    )
    CONTROLLER_OTHER_CREATURES_ENTERED_THIS_TURN = (
        "controller_other_creatures_entered_this_turn"
    )
    CONTROLLER_ARTIFACTS_ENTERED_THIS_TURN = (
        "controller_artifacts_entered_this_turn"
    )
    CONTROLLER_LIFE_GAINED_THIS_TURN = "controller_life_gained_this_turn"
    CONTROLLER_COMMITTED_CRIME_THIS_TURN = 'controller_committed_crime_this_turn'
    CONTROLLER_LIFE_LOST_THIS_TURN = "controller_life_lost_this_turn"
    CONTROLLER_PERMANENTS_SACRIFICED_THIS_TURN = (
        "controller_permanents_sacrificed_this_turn"
    )
    CONTROLLER_CREATURES_DIED_THIS_TURN = (
        "controller_creatures_died_this_turn"
    )
    ANY_CREATURE_DIED_THIS_TURN = "any_creature_died_this_turn"
    CONTROLLER_ATTACKED_THIS_TURN = "controller_attacked_this_turn"
    CONTROLLER_DISTINCT_CREATURES_ATTACKED_THIS_TURN = "controller_distinct_creatures_attacked_this_turn"
    CONTROLLER_TOKENS_CREATED_THIS_TURN = "controller_tokens_created_this_turn"
    CONTROLLER_PERMANENT_LEFT_THIS_TURN = "controller_permanent_left_this_turn"
    OPPONENT_LOST_LIFE_THIS_TURN = "opponent_lost_life_this_turn"
    CONTROLLER_ATTACKED_WITH_SUBTYPE_THIS_TURN = (
        "controller_attacked_with_subtype_this_turn"
    )
    CONTROLLER_HAND_ADVANTAGE = "controller_hand_advantage"
    CONTROLLER_LIFE_ABOVE_STARTING = "controller_life_above_starting"
    CONTROLLER_AT_OR_ABOVE_STARTING_LIFE = "controller_at_or_above_starting_life"
    CONTROLLER_BELOW_STARTING_LIFE = "controller_below_starting_life"
    CONTROLLER_AT_OR_BELOW_HALF_STARTING_LIFE = (
        "controller_at_or_below_half_starting_life"
    )
    SOURCE_ATTACKED_THIS_TURN = "source_attacked_this_turn"
    SOURCE_ATTACKED_BATTLE_THIS_TURN = "source_attacked_battle_this_turn"


BLOCK_DECLARATION_TIMING_FACTS = frozenset({
    FixedPublicStateFact.FIRST_COMBAT_BEFORE_ATTACKERS,
    FixedPublicStateFact.FIRST_COMBAT_BEFORE_BLOCKERS,
    FixedPublicStateFact.FIRST_COMBAT_BEFORE_DAMAGE,
    FixedPublicStateFact.FIRST_COMBAT_BEFORE_END,
    FixedPublicStateFact.FIRST_COMBAT_BEFORE_COMBAT,
    FixedPublicStateFact.FIRST_COMBAT_AFTER_ATTACKERS,
    FixedPublicStateFact.FIRST_COMBAT_AFTER_BLOCKERS,
    FixedPublicStateFact.FIRST_COMBAT_AFTER_DAMAGE,
    FixedPublicStateFact.FIRST_COMBAT_AFTER_END,
    FixedPublicStateFact.FIRST_COMBAT_AFTER_COMBAT,
    FixedPublicStateFact.CURRENT_COMBAT_BEFORE_ATTACKERS,
    FixedPublicStateFact.CURRENT_COMBAT_BEFORE_DAMAGE,
    FixedPublicStateFact.CURRENT_COMBAT_BEFORE_END,
    FixedPublicStateFact.CURRENT_COMBAT_AFTER_ATTACKERS,
    FixedPublicStateFact.CURRENT_COMBAT_AFTER_DAMAGE,
    FixedPublicStateFact.OWN_COMBAT_BEFORE_ATTACKERS,
    FixedPublicStateFact.OWN_COMBAT_BEFORE_BLOCKERS,
    FixedPublicStateFact.OWN_COMBAT_BEFORE_DAMAGE,
    FixedPublicStateFact.OWN_COMBAT_BEFORE_END,
    FixedPublicStateFact.OWN_COMBAT_AFTER_ATTACKERS,
    FixedPublicStateFact.OWN_COMBAT_AFTER_BLOCKERS,
    FixedPublicStateFact.OWN_COMBAT_AFTER_DAMAGE,
    FixedPublicStateFact.CURRENT_COMBAT_BEFORE_BLOCKERS,
    FixedPublicStateFact.CURRENT_COMBAT_AFTER_BLOCKERS,
    FixedPublicStateFact.CURRENT_COMBAT,
    FixedPublicStateFact.CURRENT_DECLARE_BLOCKERS_STEP,
})


def block_declaration_timing_condition(*, declare_blockers_only: bool) -> "FixedPublicStateConditionSpec":
    fact = (FixedPublicStateFact.CURRENT_DECLARE_BLOCKERS_STEP if declare_blockers_only
            else FixedPublicStateFact.CURRENT_COMBAT_AFTER_BLOCKERS)
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=1, fact=fact, schema_version=4,
    )


GREATEST_CREATURE_POWER_FACTS = frozenset({
    FixedPublicStateFact.CONTROLS_A_GREATEST_POWER_CREATURE,
    FixedPublicStateFact.CONTROLS_EACH_GREATEST_POWER_CREATURE,
})


def greatest_creature_power_condition_dependencies(value: Any) -> tuple[str, ...]:
    if not isinstance(value, Mapping) or not isinstance(value.get("fact"), str):
        return ()
    if value["fact"] not in GREATEST_CREATURE_POWER_FACTS:
        return ()
    FixedPublicStateConditionSpec.from_dict(value)
    from .public_characteristic_aggregate_model import (
        PUBLIC_POWER_THRESHOLD_CAPABILITY, PUBLIC_STAT_AGGREGATE_CAPABILITY,
    )

    return (PUBLIC_POWER_THRESHOLD_CAPABILITY, PUBLIC_STAT_AGGREGATE_CAPABILITY)


GREATEST_ARTIFACT_MANA_VALUE_CAPABILITY = "trigger.condition.greatest_artifact_mana_value"


def greatest_artifact_mana_value_condition_dependencies(value: Any) -> tuple[str, ...]:
    if (not isinstance(value, Mapping)
            or value.get("fact") != FixedPublicStateFact.CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT):
        return ()
    FixedPublicStateConditionSpec.from_dict(value)
    return ("trigger.condition.fixed_public_state", GREATEST_ARTIFACT_MANA_VALUE_CAPABILITY)


def greatest_artifact_mana_value_condition() -> "FixedPublicStateConditionSpec":
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        amount=1, schema_version=4,
        fact=FixedPublicStateFact.CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT,
    )


@dataclass(frozen=True, slots=True)
class FixedPublicStateConditionSnapshot:
    """Authoritative non-characteristic facts for one static source."""

    source_controller: str
    active_player: str | None
    controller_hand_count: int
    controller_graveyard_card_count: int
    controller_life: int
    opponent_life_totals: tuple[int, ...]
    turn_sequence: int
    source_entered_battlefield_turn_sequence: int
    source_counters: tuple[tuple[str, int], ...]
    controller_draw_count: int = 0
    controller_spell_cast_count: int = 0
    controller_noncreature_spell_cast_count: int = 0
    controller_instant_sorcery_cast_count: int = 0
    opponent_poison_counter_counts: tuple[int, ...] = ()
    player_hand_counts: tuple[int, ...] = ()
    controller_is_monarch: bool = False
    controller_has_citys_blessing: bool = False
    source_query_matches: bool | None = None
    attached_query_matches: bool | None = None
    condition_quantity: int | None = None
    controller_speed: int = 0
    term_snapshots: tuple['FixedPublicStateConditionSnapshot', ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.term_snapshots,(list,tuple)):
            raise FixedPublicStateConditionError('Boolean leaf snapshots must be an array')
        object.__setattr__(self,'term_snapshots',tuple(self.term_snapshots))
        if self.term_snapshots:
            snapshots=tuple(self.term_snapshots)
            if not 2<=len(snapshots)<=4 or any(not isinstance(child,FixedPublicStateConditionSnapshot) or child.term_snapshots for child in snapshots):
                raise FixedPublicStateConditionError('Boolean conditions require two through four flat typed snapshots')
            fields=('source_controller','active_player','turn_sequence','controller_life','opponent_life_totals',
                'controller_hand_count','controller_graveyard_card_count','source_counters')
            if any(any(getattr(child,field)!=getattr(self,field) for field in fields) for child in snapshots):
                raise FixedPublicStateConditionError('Boolean leaf snapshots must share one current source and public state')
            object.__setattr__(self,'term_snapshots',snapshots)
        if type(self.source_controller) is not str or not self.source_controller:
            raise FixedPublicStateConditionError(
                "A public-state condition requires a source controller"
            )
        if self.active_player is not None and (
            type(self.active_player) is not str or not self.active_player
        ):
            raise FixedPublicStateConditionError(
                "The active player must be a nonempty string or null"
            )
        for field_name in (
            "controller_hand_count",
            "controller_graveyard_card_count",
            "turn_sequence",
            "source_entered_battlefield_turn_sequence",
            "controller_draw_count",
            "controller_spell_cast_count",
            "controller_noncreature_spell_cast_count",
            "controller_instant_sorcery_cast_count",
        ):
            value = getattr(self, field_name)
            if type(value) is not int or value < 0:
                raise FixedPublicStateConditionError(
                    f"{field_name} must be a nonnegative integer"
                )
        if type(self.controller_life) is not int:
            raise FixedPublicStateConditionError(
                "Controller life must be an integer"
            )
        if any(type(value) is not int for value in self.opponent_life_totals):
            raise FixedPublicStateConditionError(
                "Opponent life totals must be integers"
            )
        if any(
            type(value) is not int or value < 0
            for value in self.opponent_poison_counter_counts
        ):
            raise FixedPublicStateConditionError(
                "Opponent poison-counter counts must be nonnegative integers"
            )
        if any(
            type(value) is not int or value < 0
            for value in self.player_hand_counts
        ):
            raise FixedPublicStateConditionError(
                "Player hand counts must be nonnegative integers"
            )
        if type(self.controller_is_monarch) is not bool:
            raise FixedPublicStateConditionError(
                "Controller monarch status must be boolean"
            )
        if type(self.controller_has_citys_blessing) is not bool:
            raise FixedPublicStateConditionError('City blessing snapshot must be boolean')
        if type(self.controller_speed) is not int or self.controller_speed<0:
            raise FixedPublicStateConditionError('Controller speed must be a nonnegative integer')
        normalized: list[tuple[str, int]] = []
        for raw_name, amount in self.source_counters:
            if type(raw_name) is not str:
                raise FixedPublicStateConditionError(
                    "Source counter names must be strings"
                )
            try:
                name = normalized_counter_name(raw_name)
            except CounterStateError as exc:
                raise FixedPublicStateConditionError(str(exc)) from exc
            if type(amount) is not int or amount < 0:
                raise FixedPublicStateConditionError(
                    "Source counter amounts must be nonnegative integers"
                )
            normalized.append((name, amount))
        canonical = tuple(sorted(normalized))
        if len({name for name, _amount in canonical}) != len(canonical):
            raise FixedPublicStateConditionError(
                "Source counter names must be unique"
            )
        object.__setattr__(self, "source_counters", canonical)
        for field_name in ("source_query_matches", "attached_query_matches"):
            value = getattr(self, field_name)
            if value is not None and type(value) is not bool:
                raise FixedPublicStateConditionError(
                    f"{field_name} must be a boolean or null"
                )
        if self.condition_quantity is not None and (
            type(self.condition_quantity) is not int
            or self.condition_quantity < 0
        ):
            raise FixedPublicStateConditionError(
                "condition_quantity must be a nonnegative integer or null"
            )


def _validate_public_fact_fields(
    *,
    kind: FixedPublicStateConditionKind,
    fact: FixedPublicStateFact | None,
    parameter: str | None,
    amount: int | None,
    schema_version: int,
) -> None:
    if kind is not FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST:
        if fact is not None or parameter is not None:
            raise FixedPublicStateConditionError(
                "Only public-fact conditions may carry fact fields"
            )
        return
    if not isinstance(fact, FixedPublicStateFact) or amount == 0:
        raise FixedPublicStateConditionError(
            "Public-fact conditions require a closed fact and positive threshold"
        )
    if fact is FixedPublicStateFact.CONTROLLER_UNLOCKED_ROOM_DOORS:
        if schema_version != 4 or type(amount) is not int or amount < 1 or parameter is not None:
            raise FixedPublicStateConditionError("Unlocked Room counts require a fixed positive public threshold")
        return
    if fact in BLOCK_DECLARATION_TIMING_FACTS:
        if schema_version != 4 or amount != 1 or parameter is not None:
            raise FixedPublicStateConditionError("Block declaration timing requires its exact boolean window")
        return
    if fact is FixedPublicStateFact.CONTROLS_A_GREATEST_MANA_VALUE_ARTIFACT:
        if schema_version != 4 or amount != 1 or parameter is not None:
            raise FixedPublicStateConditionError("Greatest artifact mana value requires a fixed boolean comparison")
        return
    if fact in GREATEST_CREATURE_POWER_FACTS:
        if schema_version != 4 or amount != 1 or parameter is not None:
            raise FixedPublicStateConditionError("Greatest creature power requires one closed controller comparison")
        return
    if fact is FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM:
        if schema_version != 4 or not 1 <= amount <= 10 or parameter is not None:
            raise FixedPublicStateConditionError("Opponent creature thresholds require a fixed positive creature count")
        return
    if fact is FixedPublicStateFact.OPPONENT_LAND_COUNT_MAXIMUM:
        if schema_version != 4 or not 1 <= amount <= 10 or parameter is not None:
            raise FixedPublicStateConditionError("Opponent land thresholds require a fixed positive land count")
        return
    if fact in {FixedPublicStateFact.UNIQUE_PLAYER_MAXIMUM,FixedPublicStateFact.OPPONENT_HAS_GREATER_METRIC}:
        from .player_maximum_model import validate_player_maximum_fact
        validate_player_maximum_fact(schema_version=schema_version,amount=amount,parameter=parameter)
        return
    from .initiative_model import DUNGEON_STATUS_FACTS, validate_dungeon_status_fact
    if fact.value in DUNGEON_STATUS_FACTS:
        try:
            validate_dungeon_status_fact(fact.value, amount=amount, parameter=parameter, schema_version=schema_version)
        except ValueError as exc:
            raise FixedPublicStateConditionError(str(exc)) from exc
        return
    from .public_zone_condition_model import PUBLIC_ZONE_FACTS, validate_public_zone_fact
    if fact.value in PUBLIC_ZONE_FACTS:
        validate_public_zone_fact(fact.value, amount=amount, parameter=parameter, schema_version=schema_version)
        return
    if fact is FixedPublicStateFact.CONTROLLER_CONTROLS_OWN_COMMANDER and (
            schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError('Commander presence requires one boolean current designation fact')
    if fact is FixedPublicStateFact.CONTROLLER_LACKS_RING_BEARER and (
            schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError('Ring-bearer absence requires one boolean current designation fact')
    if fact is FixedPublicStateFact.SOURCE_RENOWNED and (
            schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError('Renowned state requires one current source designation fact')
    if fact is FixedPublicStateFact.SOURCE_JESKAI_TEMUR_TEMUR_CHOSEN and (
            schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError("Temur requires one current source faction designation")
    if fact is FixedPublicStateFact.SOURCE_PAID_IMPENDING_WITH_TIME_COUNTER and (
            schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError("Impending requires one current source payment and time-counter fact")
    if fact is FixedPublicStateFact.CONTROLLER_TOKENS_CREATED_THIS_TURN and (
            schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError("Token creation requires one current-turn boolean")
    if fact is FixedPublicStateFact.CONTROLLER_COMMITTED_CRIME_THIS_TURN and (
            schema_version!=4 or amount!=1 or parameter is not None):
        raise FixedPublicStateConditionError('Crime qualification requires one current-turn history boolean')
    if fact in {
        FixedPublicStateFact.CONTROLLER_AT_OR_ABOVE_STARTING_LIFE,
        FixedPublicStateFact.CONTROLLER_BELOW_STARTING_LIFE,
    } and (schema_version != 4 or amount != 1 or parameter is not None):
        raise FixedPublicStateConditionError("Starting-life comparisons require a current boolean fact")
    if schema_version not in {3, 4}:
        if (schema_version != 7 or fact is not FixedPublicStateFact.PERMANENT_COLOR_IS_MOST_COMMON
                or amount != 1 or type(parameter) is not str or parameter not in 'WUBRG' or len(parameter) != 1):
            raise FixedPublicStateConditionError('Most-common color requires schema 7, one canonical color and a boolean threshold')
        return
    if fact is FixedPublicStateFact.PERMANENT_COLOR_IS_MOST_COMMON:
        raise FixedPublicStateConditionError('Most-common color requires current schema 7')
    if schema_version == 3 and fact in {
        FixedPublicStateFact.ANY_CREATURE_DIED_THIS_TURN,
        FixedPublicStateFact.CONTROLLER_ATTACKED_THIS_TURN,
        FixedPublicStateFact.CONTROLLER_DISTINCT_CREATURES_ATTACKED_THIS_TURN,
        FixedPublicStateFact.CONTROLLER_PERMANENT_LEFT_THIS_TURN,
        FixedPublicStateFact.OPPONENT_LOST_LIFE_THIS_TURN,
    }:
        raise FixedPublicStateConditionError("New history facts require current schema version 4")
    parameter_fact = FixedPublicStateFact.CONTROLLER_ATTACKED_WITH_SUBTYPE_THIS_TURN
    if fact is parameter_fact:
        if (
            type(parameter) is not str
            or not parameter.strip()
            or parameter != parameter.casefold()
        ):
            raise FixedPublicStateConditionError(
                "The attack-subtype fact requires one canonical parameter"
            )
    elif parameter is not None:
        raise FixedPublicStateConditionError(
            "This public fact cannot carry a parameter"
        )


@dataclass(frozen=True, slots=True)
class FixedPublicStateConditionSpec:
    """One closed condition for a fixed static characteristic effect."""

    kind: FixedPublicStateConditionKind
    amount: int | None = None
    counter_name: str | None = None
    predicate: ObjectQuerySpec | None = None
    quantity: CharacteristicQuantitySpec | None = None
    fact: FixedPublicStateFact | None = None
    fact_parameter: str | None = None
    schema_version: int = 1
    terms: tuple['FixedPublicStateConditionSpec', ...] = ()
    history_query: Any = None
    aggregate: PublicCharacteristicAggregateSpec | None = None

    def leaf_conditions(self):
        return self.terms if self.terms else (self,)

    def _validate_boolean(self):
        terms=tuple(self.terms)
        if (type(self.schema_version) is not int or self.schema_version!=6
                or self.kind not in {FixedPublicStateConditionKind.ALL,FixedPublicStateConditionKind.ANY}
                or not 2<=len(terms)<=4 or any(not isinstance(term,FixedPublicStateConditionSpec) or term.terms for term in terms)
                or any(value is not None for value in (self.amount,self.counter_name,self.predicate,self.quantity,self.fact,self.fact_parameter))):
            raise FixedPublicStateConditionError('Boolean conditions require a versioned flat composition of closed leaves')
        object.__setattr__(self,'terms',terms)

    def _validate_history(self):
        from .public_history_query_model import PublicHistoryQuerySpec
        if (type(self.schema_version) is not int or self.schema_version!=8
                or self.kind not in {FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST}
                or not isinstance(self.history_query,PublicHistoryQuerySpec) or type(self.amount) is not int or self.amount<0
                or any(v is not None for v in (self.counter_name,self.predicate,self.quantity,self.fact,self.fact_parameter)) or self.terms):
            raise FixedPublicStateConditionError('History conditions require version8, one typed query and a nonnegative threshold')

    def _validate_power_aggregate(self) -> None:
        aggregate = self.aggregate
        if (
            type(self.schema_version) is not int or self.schema_version != 9
            or self.kind is not FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST
            or type(self.amount) is not int or self.amount <= 0
            or not isinstance(aggregate, PublicCharacteristicAggregateSpec)
            or (aggregate.characteristic != "power" and not (aggregate.characteristic == "toughness" and aggregate.reduction == "sum"))
            or aggregate.reduction not in ("sum", "distinct_count")
            or aggregate.controller_relation != "source_controller"
            or aggregate.query != CONTROLLED_CREATURES_POWER_QUERY
            or any(value is not None for value in (
                self.counter_name, self.predicate, self.quantity, self.fact, self.fact_parameter, self.history_query,
            ))
            or self.terms
        ):
            raise FixedPublicStateConditionError("Power thresholds require one closed controlled-creature aggregate")

    def __post_init__(self) -> None:
        if self.schema_version == 9 or self.aggregate is not None or self.kind == FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST:
            self._validate_power_aggregate()
            return
        if self.schema_version==8 or self.history_query is not None or self.kind in {
                FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST}:
            self._validate_history()
            return
        if not isinstance(self.terms,(list,tuple)):
            raise FixedPublicStateConditionError('Boolean condition leaves must be an array')
        object.__setattr__(self,'terms',tuple(self.terms))
        if self.schema_version==6 or self.terms or self.kind in {FixedPublicStateConditionKind.ALL,FixedPublicStateConditionKind.ANY}:
            self._validate_boolean()
            return
        if not isinstance(self.kind, FixedPublicStateConditionKind):
            raise FixedPublicStateConditionError(
                "Unsupported fixed public-state condition kind"
            )
        extended_kinds = {
            FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
            FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY,
            FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
            FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
        }
        fact_kinds = {FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST}
        if type(self.schema_version) is not int or self.schema_version not in {
            1,
            2,
            3,
            4,
            5,
            7,
        }:
            raise FixedPublicStateConditionError(
                "Unsupported fixed public-state condition schema version"
            )
        amount_kinds = {
            FixedPublicStateConditionKind.CONTROLLER_GRAVEYARD_CARD_COUNT_AT_LEAST,
            FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_LEAST,
            FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST,
            FixedPublicStateConditionKind.ANY_PLAYER_HAND_COUNT_AT_MOST,
            FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST,
            FixedPublicStateConditionKind.CONTROLLER_SPELL_CAST_COUNT_AT_LEAST,
            (
                FixedPublicStateConditionKind
                .CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST
            ),
            (
                FixedPublicStateConditionKind
                .CONTROLLER_INSTANT_SORCERY_CAST_COUNT_AT_LEAST
            ),
            FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_LEAST,
            FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_MOST,
            FixedPublicStateConditionKind.OPPONENT_LIFE_AT_MOST,
            FixedPublicStateConditionKind.OPPONENT_POISON_COUNTER_AT_LEAST,
            FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
            FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST,
            FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST,
            FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
            FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
            FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
        }
        if self.kind in amount_kinds:
            if type(self.amount) is not int or self.amount < 0:
                raise FixedPublicStateConditionError(
                    "Fixed public-state thresholds must be nonnegative integers"
                )
        elif self.amount is not None:
            raise FixedPublicStateConditionError(
                "This fixed public-state condition cannot carry an amount"
            )
        if self.kind in {
            FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
            FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST,
        }:
            if type(self.counter_name) is not str:
                raise FixedPublicStateConditionError(
                    "A source-counter condition requires a counter name"
                )
            try:
                canonical = normalized_counter_name(self.counter_name)
            except CounterStateError as exc:
                raise FixedPublicStateConditionError(str(exc)) from exc
            object.__setattr__(self, "counter_name", canonical)
            if self.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST and self.amount == 0:
                raise FixedPublicStateConditionError(
                    "A source-counter condition requires a positive amount"
                )
        elif self.counter_name is not None:
            raise FixedPublicStateConditionError(
                "Only source-counter conditions may carry a counter name"
            )
        if self.kind is FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST and self.amount == 0:
            raise FixedPublicStateConditionError(
                "A source-counter condition requires a positive amount"
            )
        object_query_kinds = {
            FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
            FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY,
            FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
        }
        if self.kind in object_query_kinds:
            if not isinstance(self.predicate, ObjectQuerySpec):
                raise FixedPublicStateConditionError(
                    "Object-state conditions require one typed predicate"
                )
            if self.quantity is not None:
                raise FixedPublicStateConditionError(
                    "Object-state conditions cannot carry a quantity"
                )
        elif self.predicate is not None:
            raise FixedPublicStateConditionError(
                "Only object-state conditions may carry a predicate"
            )
        if self.kind in {
            FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST,
            FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
        }:
            if not isinstance(self.quantity, CharacteristicQuantitySpec):
                raise FixedPublicStateConditionError(
                    "Query-count conditions require one typed quantity"
                )
            if (
                self.kind is FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST
                and self.amount == 0
            ):
                raise FixedPublicStateConditionError(
                    "Query-count conditions require a positive threshold"
                )
        elif self.quantity is not None:
            raise FixedPublicStateConditionError(
                "Only query-count conditions may carry a quantity"
            )
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS:
            query = self.predicate
            if (self.schema_version != 5 or query is None or query.numeric_characteristic is None
                    or query.numeric_characteristic.characteristic.value not in {'power', 'toughness'}
                    or query.exclude_ref not in (None, '$source.zone_object')
                    or query != ObjectQuerySpec(zones=('battlefield',), types_all=('creature',),
                        exclude_ref=query.exclude_ref,
                        numeric_characteristic=query.numeric_characteristic)):
                raise FixedPublicStateConditionError('Numeric existence requires one fixed battlefield creature predicate')
        _validate_public_fact_fields(
            kind=self.kind,
            fact=self.fact,
            parameter=self.fact_parameter,
            amount=self.amount,
            schema_version=self.schema_version,
        )
        if self.kind in extended_kinds and self.schema_version != 2:
            raise FixedPublicStateConditionError(
                "Extended fixed public-state conditions require schema version 2"
            )
        if (
            self.kind not in extended_kinds | fact_kinds
            | {FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS}
            and self.schema_version != 1
        ):
            raise FixedPublicStateConditionError(
                "Legacy fixed public-state conditions require schema version 1"
            )

    def to_dict(self) -> dict[str, Any]:
        if self.schema_version == 9:
            return {
                "schema_version": 9, "kind": self.kind.value, "amount": self.amount,
                "counter_name": None, "aggregate": self.aggregate.to_dict(),
            }
        if self.schema_version==8:
            return {'schema_version':8,'kind':self.kind.value,'amount':self.amount,'counter_name':None,'history_query':self.history_query.to_dict()}
        value = {
            "schema_version": self.schema_version,
            "kind": self.kind.value,
            "amount": self.amount,
            "counter_name": self.counter_name,
        }
        if self.schema_version==6:
            value['terms']=[term.to_dict() for term in self.terms]
        elif self.schema_version in {2, 5}:
            value.update(
                {
                    "predicate": (
                        self.predicate.to_dict()
                        if self.predicate is not None
                        else None
                    ),
                    "quantity": (
                        self.quantity.to_dict()
                        if self.quantity is not None
                        else None
                    ),
                }
            )
        elif self.schema_version in {3, 4, 7}:
            value.update(
                {
                    "predicate": None,
                    "quantity": None,
                    "fact": self.fact.value if self.fact is not None else None,
                    "fact_parameter": self.fact_parameter,
                }
            )
        return value

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "FixedPublicStateConditionSpec":
        if isinstance(value, Mapping) and (value.get("schema_version") == 9 or "aggregate" in value):
            if set(value) != {"schema_version", "kind", "amount", "counter_name", "aggregate"} or value["counter_name"] is not None:
                raise FixedPublicStateConditionError("Power threshold condition fields are malformed")
            try:
                return cls(
                    FixedPublicStateConditionKind(value["kind"]), amount=value["amount"],
                    schema_version=value["schema_version"],
                    aggregate=PublicCharacteristicAggregateSpec.from_dict(value["aggregate"]),
                )
            except (ValueError, TypeError, KeyError) as exc:
                raise FixedPublicStateConditionError(str(exc)) from exc
        if isinstance(value,Mapping) and (value.get('schema_version')==8 or 'history_query' in value):
            from .public_history_query_model import PublicHistoryQuerySpec,public_history_query_dependencies
            try:
                public_history_query_dependencies(value)
                return cls(FixedPublicStateConditionKind(value['kind']),amount=value['amount'],schema_version=value['schema_version'],
                    history_query=PublicHistoryQuerySpec.from_dict(value['history_query']))
            except (ValueError,TypeError,KeyError) as exc:raise FixedPublicStateConditionError(str(exc)) from exc
        legacy_fields = {
            "schema_version",
            "kind",
            "amount",
            "counter_name",
        }
        current_fields = legacy_fields | {"predicate", "quantity"}
        fact_fields = current_fields | {"fact", "fact_parameter"}
        boolean_fields=legacy_fields|{'terms'}
        if not isinstance(value, Mapping) or frozenset(value) not in {
            frozenset(legacy_fields),
            frozenset(current_fields),
            frozenset(fact_fields),
            frozenset(boolean_fields),
        }:
            raise FixedPublicStateConditionError(
                "Fixed public-state conditions have a closed schema"
            )
        try:
            kind = FixedPublicStateConditionKind(value["kind"])
        except (TypeError, ValueError) as exc:
            raise FixedPublicStateConditionError(
                "Unsupported fixed public-state condition kind"
            ) from exc
        try:
            if (value.get('schema_version')==6)!=('terms' in value):
                raise FixedPublicStateConditionError('Boolean condition fields must match their version')
            raw_terms=value.get('terms',())
            if not isinstance(raw_terms,(list,tuple)) or any(not isinstance(term,Mapping) or term.get('schema_version')==6 for term in raw_terms):
                raise FixedPublicStateConditionError('Boolean conditions require flat typed leaves')
            predicate = (
                ObjectQuerySpec.from_dict(value["predicate"])
                if value.get("predicate") is not None
                else None
            )
            quantity = (
                CharacteristicQuantitySpec.from_dict(value["quantity"])
                if value.get("quantity") is not None
                else None
            )
            fact = (
                FixedPublicStateFact(value["fact"])
                if value.get("fact") is not None
                else None
            )
            return cls(
                schema_version=value["schema_version"],
                kind=kind,
                amount=value["amount"],
                counter_name=value["counter_name"],
                predicate=predicate,
                quantity=quantity,
                fact=fact,
                fact_parameter=value.get("fact_parameter"),
                terms=tuple(cls.from_dict(term) for term in raw_terms),
            )
        except (
            CharacteristicFragmentError,
            ObjectQueryError,
            TypeError,
            ValueError,
        ) as exc:
            raise FixedPublicStateConditionError(str(exc)) from exc

    def matches(self, snapshot: FixedPublicStateConditionSnapshot) -> bool:
        if not isinstance(snapshot, FixedPublicStateConditionSnapshot):
            raise FixedPublicStateConditionError(
                "Fixed public-state matching requires a typed snapshot"
            )
        if self.kind in {FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST,FixedPublicStateConditionKind.HISTORY_COUNT_AT_MOST}:
            return snapshot.condition_quantity is not None and (snapshot.condition_quantity>=self.amount
                if self.kind is FixedPublicStateConditionKind.HISTORY_COUNT_AT_LEAST else snapshot.condition_quantity<=self.amount)
        if self.terms:
            if len(snapshot.term_snapshots)!=len(self.terms):
                raise FixedPublicStateConditionError('Boolean matching requires each leaf snapshot')
            values=tuple(term.matches(child) for term,child in zip(self.terms,snapshot.term_snapshots))
            return all(values) if self.kind is FixedPublicStateConditionKind.ALL else any(values)
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_TURN:
            return snapshot.active_player == snapshot.source_controller
        if self.kind is FixedPublicStateConditionKind.OTHER_TURN:
            return (
                snapshot.active_player is not None
                and snapshot.active_player != snapshot.source_controller
            )
        assert self.amount is not None or self.kind in {
            FixedPublicStateConditionKind.SOURCE_ENTERED_THIS_TURN,
            FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN,
            FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
            FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY,
            FixedPublicStateConditionKind.CONTROLLER_IS_MONARCH,
            FixedPublicStateConditionKind.CONTROLLER_HAS_CITYS_BLESSING,
            FixedPublicStateConditionKind.CONTROLLER_MAX_SPEED,
            FixedPublicStateConditionKind.CONTROLLER_MORE_LIFE_THAN_OPPONENT,
            FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
        }
        if (
            self.kind
            is FixedPublicStateConditionKind.CONTROLLER_GRAVEYARD_CARD_COUNT_AT_LEAST
        ):
            return snapshot.controller_graveyard_card_count >= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_LEAST:
            return snapshot.controller_hand_count >= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_HAND_COUNT_AT_MOST:
            return snapshot.controller_hand_count <= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.ANY_PLAYER_HAND_COUNT_AT_MOST:
            return any(
                count <= int(self.amount)
                for count in snapshot.player_hand_counts
            )
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_DRAW_COUNT_AT_LEAST:
            return snapshot.controller_draw_count >= int(self.amount)
        if (
            self.kind
            is FixedPublicStateConditionKind.CONTROLLER_SPELL_CAST_COUNT_AT_LEAST
        ):
            return snapshot.controller_spell_cast_count >= int(self.amount)
        if (
            self.kind
            is FixedPublicStateConditionKind
            .CONTROLLER_NONCREATURE_SPELL_CAST_COUNT_AT_LEAST
        ):
            return snapshot.controller_noncreature_spell_cast_count >= int(
                self.amount
            )
        if (
            self.kind
            is FixedPublicStateConditionKind
            .CONTROLLER_INSTANT_SORCERY_CAST_COUNT_AT_LEAST
        ):
            return snapshot.controller_instant_sorcery_cast_count >= int(
                self.amount
            )
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_LEAST:
            return snapshot.controller_life >= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_LIFE_AT_MOST:
            return snapshot.controller_life <= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.OPPONENT_LIFE_AT_MOST:
            return any(
                life <= int(self.amount)
                for life in snapshot.opponent_life_totals
            )
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_MORE_LIFE_THAN_OPPONENT:
            return any(
                snapshot.controller_life > life
                for life in snapshot.opponent_life_totals
            )
        if (
            self.kind
            is FixedPublicStateConditionKind.OPPONENT_POISON_COUNTER_AT_LEAST
        ):
            return any(
                amount >= int(self.amount)
                for amount in snapshot.opponent_poison_counter_counts
            )
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_IS_MONARCH:
            return snapshot.controller_is_monarch
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_HAS_CITYS_BLESSING:
            return snapshot.controller_has_citys_blessing
        if self.kind is FixedPublicStateConditionKind.CONTROLLER_MAX_SPEED:
            return snapshot.controller_speed==4
        if self.kind is FixedPublicStateConditionKind.SOURCE_ENTERED_THIS_TURN:
            return (
                snapshot.turn_sequence > 0
                and snapshot.source_entered_battlefield_turn_sequence
                == snapshot.turn_sequence
            )
        if self.kind is FixedPublicStateConditionKind.SOURCE_ENTERED_BEFORE_THIS_TURN:
            return 0 <= snapshot.source_entered_battlefield_turn_sequence < snapshot.turn_sequence
        if self.kind is FixedPublicStateConditionKind.SOURCE_TOTAL_COUNTERS_AT_LEAST:
            return sum(amount for _, amount in snapshot.source_counters) >= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST:
            counters = dict(snapshot.source_counters)
            return counters.get(str(self.counter_name), 0) >= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.SOURCE_COUNTER_AT_MOST:
            counters = dict(snapshot.source_counters)
            return counters.get(str(self.counter_name), 0) <= int(self.amount)
        if self.kind is FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY:
            return snapshot.source_query_matches is True
        if self.kind in {
            FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS,
            FixedPublicStateConditionKind.PUBLIC_POWER_AGGREGATE_AT_LEAST,
        }:
            return snapshot.condition_quantity is not None and snapshot.condition_quantity > 0
        if self.kind is FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY:
            return snapshot.attached_query_matches is True
        if self.kind is FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST:
            return (
                snapshot.condition_quantity is not None
                and snapshot.condition_quantity >= int(self.amount)
            )
        if self.kind is FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST:
            return (
                snapshot.condition_quantity is not None
                and snapshot.condition_quantity <= int(self.amount)
            )
        if self.kind is FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST:
            return (
                snapshot.condition_quantity is not None
                and snapshot.condition_quantity >= int(self.amount)
            )
        raise FixedPublicStateConditionError(
            "Unsupported fixed public-state condition kind"
        )


__all__ = [
    "FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID",
    "FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD",
    "FIXED_PUBLIC_STATE_INTERVENING_COVERAGE",
    "FixedPublicStateConditionError",
    "FixedPublicStateConditionKind",
    "FixedPublicStateFact",
    "FixedPublicStateConditionSnapshot",
    "FixedPublicStateConditionSpec",
]
