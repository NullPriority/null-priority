from __future__ import annotations

"""Typed battlefield-static casting and stack-counter rules."""

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from typing import Any, Mapping, Protocol, Sequence

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attachments import attached_player_seat, attached_object_identity
from ..card_program_faces import program_matches_face
from ..carddb import CardDatabase
from ..card_printing import normalized_printing_name
from ..cast_timing import CastTimingPermission
from ..characteristic_read_frames import memoized_characteristic_read
from ..errors import GameRuleError
from ..enchant_spec import (
    AuraRuleError,
    EnchantSpec,
    enchant_spec_from_dict,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..object_query import ObjectQueryResult, object_matches_query, object_query_result
from ..rules.capabilities import load_default_capability_registry
from ..static_player_restriction_model import StaticPlayerRestrictionSpec, StaticPlayerRestrictionKind
from .battlefield_blitz import BattlefieldBlitzHandler, BattlefieldBlitzKind, BattlefieldBlitzSpec
from .battlefield_cascade_grants import BattlefieldCascadeGrantHandler, BattlefieldCascadeGrantSpec
from .battlefield_evoke_grants import BattlefieldEvokeGrantHandler, ElementalEvokeGrant
from .battlefield_ripple_grants import BattlefieldRippleGrantHandler, BattlefieldRippleGrantSpec
from ..rules.demonstrate import BattlefieldDemonstrateGrantHandler, BattlefieldDemonstrateGrantSpec
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError
from .current_ability_components import battlefield_program_sources, program_is_current_on_source
from .linked_exile_name_cast import LinkedExileNameCast, LinkedExileNameCastHandler


STATIC_CAST_RULE_EVENT = "cast.static.rule"
STATIC_CAST_TIMING_HANDLER_ID = "rule.cast.timing.fixed-query.v1"
STATIC_CAST_PROHIBITION_HANDLER_ID = "rule.cast.prohibition.fixed-public.v1"
STATIC_CAST_LIMIT_HANDLER_ID = "rule.cast.limit.once-per-turn.v1"
STATIC_UNCOUNTERABLE_HANDLER_ID = "rule.stack.uncounterable.fixed-query.v1"
SPLIT_SECOND_HANDLER_ID = "rule.stack.split-second.v1"
SPLIT_SECOND_CAPABILITY = "priority.stack.split_second"
OPPONENT_EVEN_MANA_VALUE_CAPABILITY = "casting.prohibition.opponent_even_mana_value"
OPPONENT_EVEN_MANA_VALUE_DEPENDENCIES = ("casting.prohibition.fixed_public", OPPONENT_EVEN_MANA_VALUE_CAPABILITY)
SPLIT_SECOND_GRANT_HANDLER_ID = "rule.stack.controller-spell-split-second.v1"
SPLIT_SECOND_GRANT_CAPABILITY = "priority.stack.controller_spell_split_second_grant"
SPLIT_SECOND_GRANT_QUERY = ObjectQuerySpec(types_any=("instant", "sorcery"), excluded_types=("land",))
OPPONENT_SORCERY_TIMING_CAPABILITY = "casting.prohibition.opponents_sorcery_timing"
OPPONENT_SORCERY_TIMING_DEPENDENCIES = ("casting.prohibition.fixed_public", OPPONENT_SORCERY_TIMING_CAPABILITY)
FIRST_CREATURE_TIMING_COST_CAPABILITY = "casting.timing.first_creature_generic_reduction"
FIRST_CREATURE_TIMING_COST_DEPENDENCIES = (
    FIRST_CREATURE_TIMING_COST_CAPABILITY, "casting.timing.fixed_query_static", "casting.cost.modifier.fixed_query",
)
FIRST_CREATURE_TIMING_COST_QUERY = ObjectQuerySpec(types_all=("creature",), excluded_types=("land",))


class StaticCastRuleKind(StrEnum):
    TIMING_PERMISSION = "timing_permission"
    CAST_PROHIBITION = "cast_prohibition"
    CAST_LIMIT = "cast_limit"
    UNCOUNTERABLE = "uncounterable"
    SPLIT_SECOND = "split_second"


class StaticCastPlayerScope(StrEnum):
    SOURCE_CONTROLLER = "source_controller"
    SOURCE_OPPONENTS = "source_opponents"
    ALL_PLAYERS = "all_players"
    ENCHANTED_PLAYER = "enchanted_player"


class StaticCastCondition(StrEnum):
    ALWAYS = "always"
    COMBAT = "combat"
    SOURCE_CONTROLLER_TURN = "source_controller_turn"
    SOURCE_TAPPED = "source_tapped"
    OPPONENT_CAST_SPELL_THIS_TURN = "opponent_cast_spell_this_turn"
    FIRST_CREATURE_THIS_TURN = "first_creature_this_turn"
    PLAYER_ATTACKED_WITH_CREATURE_THIS_TURN = "player_attacked_with_creature_this_turn"
    OPPONENT_END_STEP = "opponent_end_step"
    OUTSIDE_SORCERY_TIMING = "outside_sorcery_timing"
    CASTER_LAND_MANA_VALUE_LIMIT = "caster_land_mana_value_limit"
    NONCREATURE_MANA_VALUE_AT_LEAST_FOUR = "noncreature_mana_value_at_least_four"
    NONCREATURE_MANA_COST_HAS_X = "noncreature_mana_cost_has_x"
    EVEN_MANA_VALUE = "even_mana_value"
    OWN_CAST_MANA_VALUE_AT_LEAST_FIVE = "own_cast_mana_value_at_least_five"
    CONTROLLED_CREATURE_POWER_AT_LEAST_FIVE = "controlled_creature_power_at_least_five"


_MANA_VALUE_CAST_CONDITIONS = frozenset({
    StaticCastCondition.CASTER_LAND_MANA_VALUE_LIMIT,
    StaticCastCondition.NONCREATURE_MANA_VALUE_AT_LEAST_FOUR,
    StaticCastCondition.NONCREATURE_MANA_COST_HAS_X,
})


@dataclass(frozen=True, slots=True)
class StaticCastRuleSourceContext:
    source_ref: str
    source_logical_object_id: str
    source_controller: str
    source_tapped: bool
    chosen_name: str
    attached_player: str | None
    source_attached_creature: bool = False
    source_object_id: str | None = None


@dataclass(frozen=True, slots=True)
class StaticCastRule:
    kind: StaticCastRuleKind
    player_scope: StaticCastPlayerScope
    spell_queries: tuple[ObjectQuerySpec, ...]
    condition: StaticCastCondition
    origin_zones: tuple[str, ...]
    maximum_per_turn: int | None
    chosen_name: bool
    affects_abilities: bool
    required_enchant_spec: EnchantSpec | None
    source_ref: str
    source_logical_object_id: str
    source_controller: str
    source_tapped: bool
    source_chosen_name: str
    source_attached_player: str | None
    player_restriction: StaticPlayerRestrictionSpec | None = None
    source_attached_creature: bool = False
    linked_exile_names: LinkedExileNameCast | None = None


@dataclass(frozen=True, slots=True)
class StaticCastRuleHandler:
    handler_id: str
    kind: StaticCastRuleKind
    capability_dependencies: tuple[str, ...]
    schema_version: int = 1
    family: str = "rule.cast.static"
    event: str = STATIC_CAST_RULE_EVENT
    rule_references: tuple[str, ...] = (
        "101.2",
        "117.1a",
        "601.2",
        "601.2e",
        "601.3",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> dict[str, Any]:
        restriction = (StaticPlayerRestrictionSpec.from_dict(descriptor['player_restriction'])
            if 'player_restriction' in descriptor else None)
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "kind",
                "player_scope",
                "spell_queries",
                "condition",
                "origin_zones",
                "maximum_per_turn",
                "chosen_name",
                "affects_abilities",
                "required_enchant_spec",
                *({'player_restriction'} if restriction is not None else ()),
            },
            field="Static cast-rule handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Static cast-rule handler ID mismatch")
        if (
            type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError("Unsupported static cast-rule schema version")
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"Static cast-rule handlers must use {self.event}"
            )
        return self._validate_cast_prohibition(descriptor, restriction)


    def _validate_cast_prohibition(self, descriptor, restriction):
        try:
            kind = StaticCastRuleKind(descriptor["kind"])
            scope = StaticCastPlayerScope(descriptor["player_scope"])
            condition = StaticCastCondition(descriptor["condition"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError("Static cast-rule enums are closed") from exc
        if kind is not self.kind:
            raise SemanticNodeError("Static cast-rule kind does not match handler")
        raw_queries = descriptor["spell_queries"]
        if not isinstance(raw_queries, list):
            raise SemanticNodeError("Static cast-rule queries must be an array")
        try:
            queries = tuple(ObjectQuerySpec.from_dict(value) for value in raw_queries)
        except (ObjectQueryError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if not queries or any("land" not in query.excluded_types for query in queries):
            raise SemanticNodeError(
                "Static cast-rule spell queries must exclude lands"
            )
        if len(queries) != len({repr(query) for query in queries}):
            raise SemanticNodeError("Static cast-rule queries must be unique")
        raw_zones = descriptor["origin_zones"]
        if not isinstance(raw_zones, list) or any(
            type(value) is not str or value not in {"graveyard", "library"}
            for value in raw_zones
        ):
            raise SemanticNodeError("Static cast-rule origin zones are closed")
        zones = tuple(sorted(set(raw_zones)))
        maximum = descriptor["maximum_per_turn"]
        if maximum is not None and (type(maximum) is not int or maximum != 1):
            raise SemanticNodeError("Static cast limits support only one per turn")
        for field_name in ("chosen_name", "affects_abilities"):
            if type(descriptor[field_name]) is not bool:
                raise SemanticNodeError(f"Static cast-rule {field_name} must be boolean")
        if kind is StaticCastRuleKind.CAST_LIMIT and maximum != 1:
            raise SemanticNodeError("Static cast-limit rules require maximum one")
        if kind is not StaticCastRuleKind.CAST_LIMIT and maximum is not None:
            raise SemanticNodeError("Only static cast-limit rules have a maximum")
        if zones and kind is not StaticCastRuleKind.CAST_PROHIBITION:
            raise SemanticNodeError("Only cast prohibitions constrain origin zones")
        if descriptor["chosen_name"] and kind is not StaticCastRuleKind.CAST_PROHIBITION:
            raise SemanticNodeError("Only cast prohibitions use a chosen name")
        if descriptor["affects_abilities"] and kind is not StaticCastRuleKind.UNCOUNTERABLE:
            raise SemanticNodeError("Only uncounterable rules may affect abilities")
        if condition in {StaticCastCondition.PLAYER_ATTACKED_WITH_CREATURE_THIS_TURN,
                         StaticCastCondition.OUTSIDE_SORCERY_TIMING} and (
            kind is not StaticCastRuleKind.CAST_PROHIBITION or scope is not StaticCastPlayerScope.SOURCE_OPPONENTS
            or queries != (ObjectQuerySpec(excluded_types=('land',)),) or zones or descriptor['chosen_name']
        ):
            family = "Sorcery timing" if condition is StaticCastCondition.OUTSIDE_SORCERY_TIMING else "Attack history"
            raise SemanticNodeError(f"{family} requires an all-spell prohibition for the source opponents")
        if restriction is not None:
            expected_kind = (StaticCastRuleKind.CAST_LIMIT if restriction.kind is StaticPlayerRestrictionKind.NONARTIFACT_LIMIT
                else StaticCastRuleKind.CAST_PROHIBITION)
            if kind is not expected_kind or condition is not StaticCastCondition.ALWAYS or zones or descriptor['chosen_name']:
                raise SemanticNodeError('Static player restriction cannot widen its fixed cast family')
            expected_scope = (StaticCastPlayerScope.SOURCE_OPPONENTS if restriction.kind in {
                StaticPlayerRestrictionKind.OPPONENT_NONHAND, StaticPlayerRestrictionKind.SOURCE_TURN_OPPONENTS}
                else StaticCastPlayerScope.ALL_PLAYERS)
            expected_query = ObjectQuerySpec(excluded_types=('artifact', 'land') if restriction.kind is StaticPlayerRestrictionKind.NONARTIFACT_LIMIT else ('land',))
            if scope is not expected_scope or queries != (expected_query,):
                raise SemanticNodeError('Static player restrictions require their exact spell and player scope')
        raw_enchant_spec = descriptor["required_enchant_spec"]
        if raw_enchant_spec is None:
            required_enchant_spec = None
        else:
            try:
                required_enchant_spec = enchant_spec_from_dict(raw_enchant_spec)
            except (AuraRuleError, TypeError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            if kind is not StaticCastRuleKind.TIMING_PERMISSION:
                raise SemanticNodeError(
                    "Only static timing permissions use an Enchant restriction"
                )
        if kind is StaticCastRuleKind.SPLIT_SECOND and (
            scope is not StaticCastPlayerScope.SOURCE_CONTROLLER or condition is not StaticCastCondition.ALWAYS
            or queries != (SPLIT_SECOND_GRANT_QUERY,) or required_enchant_spec is not None or restriction is not None
        ):
            raise SemanticNodeError("A battlefield split-second grant requires the controller's instant and sorcery spells")
        if condition is StaticCastCondition.FIRST_CREATURE_THIS_TURN and (
            kind is not StaticCastRuleKind.TIMING_PERMISSION or scope is not StaticCastPlayerScope.SOURCE_CONTROLLER
            or queries != (FIRST_CREATURE_TIMING_COST_QUERY,) or required_enchant_spec is not None or restriction is not None
        ):
            raise SemanticNodeError("First-creature flash and reduction require the original controller and creature spell")
        if condition in _MANA_VALUE_CAST_CONDITIONS:
            expected_scope = (
                StaticCastPlayerScope.SOURCE_OPPONENTS
                if condition is StaticCastCondition.CASTER_LAND_MANA_VALUE_LIMIT
                else StaticCastPlayerScope.ALL_PLAYERS
            )
            if (
                kind is not StaticCastRuleKind.CAST_PROHIBITION or scope is not expected_scope
                or queries != (ObjectQuerySpec(excluded_types=("creature", "land")),)
                or zones or descriptor["chosen_name"] or required_enchant_spec is not None or restriction is not None
            ):
                raise SemanticNodeError("Mana-value cast conditions require their exact noncreature prohibitions")
        if condition is StaticCastCondition.OWN_CAST_MANA_VALUE_AT_LEAST_FIVE and (
            kind is not StaticCastRuleKind.UNCOUNTERABLE or scope is not StaticCastPlayerScope.SOURCE_CONTROLLER
            or queries != (ObjectQuerySpec(excluded_types=("land",)),)
            or zones or descriptor["chosen_name"] or descriptor["affects_abilities"]
            or required_enchant_spec is not None or restriction is not None
        ):
            raise SemanticNodeError("High-value counter protection requires one originally cast controller spell")
        if condition is StaticCastCondition.CONTROLLED_CREATURE_POWER_AT_LEAST_FIVE and (
            kind is not StaticCastRuleKind.UNCOUNTERABLE or scope is not StaticCastPlayerScope.SOURCE_CONTROLLER
            or queries != (ObjectQuerySpec(types_all=("creature",), excluded_types=("land",)),)
            or zones or descriptor["chosen_name"] or descriptor["affects_abilities"]
            or required_enchant_spec is not None or restriction is not None
        ):
            raise SemanticNodeError("High-power creature counter protection requires controller creature spells")
        if condition is StaticCastCondition.EVEN_MANA_VALUE and (
            kind is not StaticCastRuleKind.CAST_PROHIBITION or scope is not StaticCastPlayerScope.SOURCE_OPPONENTS
            or queries != (ObjectQuerySpec(excluded_types=("land",)),)
            or zones or descriptor["chosen_name"] or descriptor["affects_abilities"]
            or required_enchant_spec is not None or restriction is not None
        ):
            raise SemanticNodeError("Even mana-value casting prohibition requires its exact opponent spell scope")
        return {
            "kind": kind,
            "scope": scope,
            "queries": queries,
            "condition": condition,
            "zones": zones,
            "maximum": maximum,
            "chosen_name": descriptor["chosen_name"],
            "affects_abilities": descriptor["affects_abilities"],
            "required_enchant_spec": required_enchant_spec,
            "player_restriction": restriction,
        }

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: StaticCastRuleSourceContext,
    ) -> tuple[StaticCastRule, ...]:
        value = self.validate(descriptor)
        return (
            StaticCastRule(
                kind=value["kind"],
                player_scope=value["scope"],
                spell_queries=value["queries"],
                condition=value["condition"],
                origin_zones=value["zones"],
                maximum_per_turn=value["maximum"],
                chosen_name=value["chosen_name"],
                affects_abilities=value["affects_abilities"],
                required_enchant_spec=value["required_enchant_spec"],
                source_ref=context.source_ref,
                source_logical_object_id=context.source_logical_object_id,
                source_controller=context.source_controller,
                source_tapped=context.source_tapped,
                source_chosen_name=normalized_printing_name(context.chosen_name),
                source_attached_player=context.attached_player,
                player_restriction=value['player_restriction'],
                source_attached_creature=context.source_attached_creature,
            ),
        )


@dataclass(frozen=True, slots=True)
class SplitSecondHandler:
    handler_id: str = SPLIT_SECOND_HANDLER_ID
    schema_version: int = 1
    family: str = 'rule.stack.split_second'
    event: str = STATIC_CAST_RULE_EVENT
    rule_references: tuple[str,...] = ('702.61a','702.61b','702.61c')
    capability_dependencies: tuple[str,...] = (SPLIT_SECOND_CAPABILITY,)

    def validate(self,descriptor):
        exact_fields(descriptor,{'handler_id','schema_version','event'},field='Split second handler')
        if descriptor['handler_id']!=self.handler_id or type(descriptor['schema_version']) is not int or descriptor['schema_version']!=1 or descriptor['event']!=self.event:
            raise SemanticNodeError('Split second descriptor identity is malformed')
        return StaticCastRuleKind.SPLIT_SECOND

    def lower(self,descriptor,context):
        return (self.validate(descriptor),)


class StaticCastRuleRegistry(
    RuntimeComponentRegistry[StaticCastRuleSourceContext, StaticCastRule | BattlefieldBlitzSpec | BattlefieldCascadeGrantSpec | BattlefieldRippleGrantSpec | BattlefieldDemonstrateGrantSpec | ElementalEvokeGrant]
):
    pass


@lru_cache(maxsize=1)
def default_static_cast_rule_registry() -> StaticCastRuleRegistry:
    registry = StaticCastRuleRegistry(
        (
            SplitSecondHandler(),
            StaticCastRuleHandler(
                SPLIT_SECOND_GRANT_HANDLER_ID,
                StaticCastRuleKind.SPLIT_SECOND,
                (SPLIT_SECOND_CAPABILITY, SPLIT_SECOND_GRANT_CAPABILITY),
                rule_references=("611.3b", "613.1f", "702.61a", "702.61b", "702.61c"),
            ),
            BattlefieldBlitzHandler(BattlefieldBlitzKind.PRINTED_COST_GRANT),
            BattlefieldBlitzHandler(BattlefieldBlitzKind.COMMANDER_HISTORY_REDUCTION),
            BattlefieldCascadeGrantHandler(),
            BattlefieldRippleGrantHandler(),
            BattlefieldDemonstrateGrantHandler(),
            BattlefieldEvokeGrantHandler(),
            LinkedExileNameCastHandler(),
            StaticCastRuleHandler(
                STATIC_CAST_TIMING_HANDLER_ID,
                StaticCastRuleKind.TIMING_PERMISSION,
                ("casting.timing.fixed_query_static",),
            ),
            StaticCastRuleHandler(
                STATIC_CAST_PROHIBITION_HANDLER_ID,
                StaticCastRuleKind.CAST_PROHIBITION,
                ("casting.prohibition.fixed_public",),
            ),
            StaticCastRuleHandler(
                STATIC_CAST_LIMIT_HANDLER_ID,
                StaticCastRuleKind.CAST_LIMIT,
                ("casting.limit.once_per_turn_static",),
            ),
            StaticCastRuleHandler(
                STATIC_UNCOUNTERABLE_HANDLER_ID,
                StaticCastRuleKind.UNCOUNTERABLE,
                ("stack.counter.prohibition.fixed_query_static",),
            ),
        )
    )
    capabilities = load_default_capability_registry()
    # Optional handlers must remain absent from compiler discovery until
    # their own dependencies are trusted. Binding still checks the profile.
    from ..cascade import CascadeLandHandler

    land = CascadeLandHandler()
    if all((capabilities.capability(key) or {}).get("status") == "trusted"
           for key in land.capability_dependencies):
        registry.register(land)
    return registry.freeze_with_capabilities(capabilities)


class StaticCastRuleHost(Protocol):
    card_db: CardDatabase
    state: Any
    active_seats: Sequence[str]
    semantics: Any

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> Sequence[Any]: ...

    def _effective_card_data(self, card: Any, **kwargs: Any) -> Mapping[str, Any]: ...

    def _type_parts(self, value: str) -> tuple[set[str], set[str], set[str]]: ...

    def _public_object_query_result(self, card: Any) -> ObjectQueryResult: ...

    def _current_turn_history(self, kind: str) -> Sequence[Any]: ...

    def _sorcery_timing(self, player: str) -> None: ...

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _compiled_enchant_spec(
        self,
        card: Any,
        *,
        face_name: str | None = None,
    ) -> EnchantSpec | None: ...


def split_second_is_active(host: StaticCastRuleHost) -> bool:
    """Read intrinsic and currently granted split second on actual stack spells."""
    spells = []
    intrinsic = False
    for item in host.state.stack:
        if item.kind not in {'spell','spell_copy'}:continue
        card=host.state.cards.get(item.card_object_id or '')
        if card is None or card.zone!='stack':continue
        spells.append((item.controller, card))
        source=host.state.cards.get(item.source_object_id or '') if item.kind=='spell_copy' else card
        source=source or card
        record=host.card_record(source)
        if record is None:continue
        for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id,active_zone='stack',event=STATIC_CAST_RULE_EVENT):
            if not host.semantic_program_is_current_trusted(program) or not program_matches_face(record,program,source,prospective_name=item.chosen_face):continue
            for descriptor in program.handlers:
                if descriptor.get('handler_id')==SPLIT_SECOND_HANDLER_ID:
                    SplitSecondHandler().validate(descriptor)
                    intrinsic = True
    # Check every trusted instance before folding redundancy (CR 702.61c).
    if intrinsic:
        return True
    if not spells:
        return False
    grants = tuple(rule for rule in active_static_cast_rules(host, handler_id=SPLIT_SECOND_GRANT_HANDLER_ID)
                   if rule.kind is StaticCastRuleKind.SPLIT_SECOND)
    if not grants:
        return False
    return any(
        _rule_matches_spell(rule, row, spell_name=row.printed_name)
        for player, card in spells
        for rule in grants
        if _scope_applies(rule, player)
        for row in (spell_query_result(host, card),)
    )


def controller_spell_split_second_dependencies(program):
    if not any(row.get("handler_id") == SPLIT_SECOND_GRANT_HANDLER_ID for row in program.handlers):
        return ()
    if ((program.event, program.active_zone) != (STATIC_CAST_RULE_EVENT, "battlefield")
            or len(program.handlers) != 1 or program.effects or program.cost_schema is not None
            or program.target_schema is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("The grant requires the current battlefield source and its exact static ability")
    return (SPLIT_SECOND_CAPABILITY, SPLIT_SECOND_GRANT_CAPABILITY)


def source_is_attached_to_creature(host: StaticCastRuleHost, source: Any) -> bool:
    identity=attached_object_identity(host.state.cards,source)
    if identity is None:return False
    target=host.state.cards.get(identity.object_id)
    if target is None or target.zone!='battlefield' or target.phased_out:return False
    from ..characteristic_evaluation import type_parts
    from ..continuous_effect_model import Layer
    return 'creature' in type_parts(str(host._effective_card_data(target,maximum_layer=Layer.TYPE).get('type_line') or ''))[0]


def active_static_cast_rules(host: StaticCastRuleHost, *, handler_id: str | None = None) -> tuple[StaticCastRule, ...]:
    """Read the same battlefield cast rules throughout one pure catalog."""
    return memoized_characteristic_read(
        host, ("active-static-cast-rules", handler_id),
        lambda: _collect_static_cast_rules(host, handler_id=handler_id),
    )


def _collect_static_cast_rules(
    host: StaticCastRuleHost, *, handler_id: str | None = None,
) -> tuple[StaticCastRule, ...]:
    registry = default_static_cast_rule_registry()
    rules: list[StaticCastRule] = []
    for source, record, programs, _ in battlefield_program_sources(host, STATIC_CAST_RULE_EVENT):
        for program in programs:
            if handler_id is not None and not any(row.get("handler_id") == handler_id for row in program.handlers):
                continue
            if not program_is_current_on_source(host, source, record, program):
                continue
            context = StaticCastRuleSourceContext(
                source_ref=source.ref,
                source_logical_object_id=source.logical_object_id,
                source_controller=source.controller,
                source_tapped=bool(source.tapped),
                chosen_name=str(source.annotations.get("chosen_name") or ""),
                attached_player=attached_player_seat(source),
                source_attached_creature=source_is_attached_to_creature(host,source),
                source_object_id=source.object_id,
            )
            for descriptor in program.handlers:
                component_id = descriptor.get("handler_id")
                if ((handler_id is None or component_id == handler_id)
                        and component_id != SPLIT_SECOND_HANDLER_ID and registry.describe(str(component_id or ""))):
                    rules.extend(registry.lower(descriptor, context))
    return tuple(
        sorted(
            rules,
            key=lambda rule: (
                rule.kind.value,
                rule.source_ref,
                rule.source_logical_object_id,
            ),
        )
    )


def _scope_applies(rule: StaticCastRule, player: str) -> bool:
    if rule.player_scope is StaticCastPlayerScope.ALL_PLAYERS:
        return True
    if rule.player_scope is StaticCastPlayerScope.SOURCE_CONTROLLER:
        return player == rule.source_controller
    if rule.player_scope is StaticCastPlayerScope.ENCHANTED_PLAYER:
        return player == rule.source_attached_player
    return player != rule.source_controller


def static_cast_descriptor_variant_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    condition = value.get("condition")
    dependencies = {
        StaticCastCondition.OUTSIDE_SORCERY_TIMING: OPPONENT_SORCERY_TIMING_DEPENDENCIES,
        StaticCastCondition.EVEN_MANA_VALUE: OPPONENT_EVEN_MANA_VALUE_DEPENDENCIES,
        StaticCastCondition.FIRST_CREATURE_THIS_TURN: FIRST_CREATURE_TIMING_COST_DEPENDENCIES,
    }.get(condition)
    if dependencies is None:
        return ()
    first_creature = condition == StaticCastCondition.FIRST_CREATURE_THIS_TURN
    handler = StaticCastRuleHandler(
        STATIC_CAST_TIMING_HANDLER_ID if first_creature else STATIC_CAST_PROHIBITION_HANDLER_ID,
        StaticCastRuleKind.TIMING_PERMISSION if first_creature else StaticCastRuleKind.CAST_PROHIBITION,
        dependencies,
    )
    from ..replacement.immutable import FrozenMap, thaw_value

    try:
        handler.validate(thaw_value(FrozenMap(value)))
    except SemanticNodeError as exc:
        raise ValueError(str(exc)) from exc
    return dependencies


def _has_sorcery_timing(host: StaticCastRuleHost, player: str) -> bool:
    if host.state.priority_player != player:
        return False
    try:
        host._sorcery_timing(player)
    except GameRuleError:
        return False
    return True


def _condition_applies(host: StaticCastRuleHost, rule: StaticCastRule, *, player: str | None = None) -> bool:
    if rule.condition is StaticCastCondition.OUTSIDE_SORCERY_TIMING:
        return player is not None and not _has_sorcery_timing(host, player)
    if rule.condition in _MANA_VALUE_CAST_CONDITIONS or rule.condition in {
        StaticCastCondition.EVEN_MANA_VALUE,
        StaticCastCondition.CONTROLLED_CREATURE_POWER_AT_LEAST_FIVE,
    }:
        # These conditions use the selected spell characteristics/mana cost.
        return False
    if rule.condition is StaticCastCondition.ALWAYS:
        return True
    if rule.condition is StaticCastCondition.FIRST_CREATURE_THIS_TURN:
        from ..native_rules import native

        return native.native_first_creature_cast_available(host._current_turn_history("spell_cast"), rule.source_controller)
    if rule.condition is StaticCastCondition.COMBAT:
        return host.state.phase == "combat"
    if rule.condition is StaticCastCondition.SOURCE_CONTROLLER_TURN:
        return host.state.active_player == rule.source_controller
    if rule.condition is StaticCastCondition.SOURCE_TAPPED:
        return rule.source_tapped
    if rule.condition is StaticCastCondition.PLAYER_ATTACKED_WITH_CREATURE_THIS_TURN:
        return player is not None and any(
            event.actor == player for event in host._current_turn_history('creature_attacked'))
    if rule.condition is StaticCastCondition.OPPONENT_END_STEP:
        return bool(
            host.state.step == "end_step"
            and host.state.active_player != rule.source_controller
        )
    return any(
        event.actor in host.active_seats
        and event.actor != rule.source_controller
        for event in host._current_turn_history("spell_cast")
    )


def spell_query_result(
    host: StaticCastRuleHost,
    card: Any,
    *,
    face: Mapping[str, Any] | None = None,
    casting_player: str | None = None,
) -> ObjectQueryResult:
    from ..compiled_cast_timing import ProspectiveMaskFace

    if isinstance(face, ProspectiveMaskFace):
        from dataclasses import replace

        # Origin restrictions use the original card.zone in the caller.
        # Never overlay physical fields or reapply cross-zone effects here.
        view = replace(card, printed_name="", controller=casting_player or card.controller,
                       face_down=True, zone="stack")
        return object_query_result(
            view, face, type_parts=host._type_parts(face["type_line"]),
            known_to_actor=True, attached_to_ref=None,
        )
    effective = dict(host._effective_card_data(card))
    if face is not None:
        for key in ("name", "type_line", "colors", "keywords", "mana_value"):
            if face.get(key) is not None:
                effective[key] = face[key]
    if casting_player is not None:
        from ..rules.cross_zone_characteristics import prospective_cross_zone_spell_type_line

        selected = face.get("type_line") if face is not None else None
        type_line = prospective_cross_zone_spell_type_line(host, card, casting_player, selected)
        if type_line is not None:
            effective["type_line"] = type_line
    return object_query_result(
        card,
        effective,
        type_parts=host._type_parts(str(effective.get("type_line") or "")),
        known_to_actor=True,
        attached_to_ref=None,
    )


def _announced_spell_name(face: Mapping[str, Any] | None, row: ObjectQueryResult) -> str:
    # Face-down spells explicitly have no name. Never restore the physical name.
    selected = face.get("name") if face is not None else None
    return row.printed_name if selected is None else str(selected)


def _rule_matches_spell(
    rule: StaticCastRule,
    row: ObjectQueryResult,
    *,
    spell_name: str,
    enchant_spec: EnchantSpec | None = None,
) -> bool:
    if rule.chosen_name and (
        not rule.source_chosen_name
        or normalized_printing_name(spell_name) != normalized_printing_name(rule.source_chosen_name)
    ):
        return False
    if (
        rule.required_enchant_spec is not None
        and enchant_spec != rule.required_enchant_spec
    ):
        return False
    return any(object_matches_query(row, query) for query in rule.spell_queries)


def active_first_creature_cost_reductions(host, player, row):
    from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierSpec

    if "creature" not in row.types:
        return ()
    return tuple(
        PublicCastCostModifierSpec(CastCostAffectedController.SOURCE_CONTROLLER, rule.spell_queries, -2)
        for rule in active_static_cast_rules(host)
        if rule.condition is StaticCastCondition.FIRST_CREATURE_THIS_TURN
        and _scope_applies(rule, player) and _condition_applies(host, rule)
        and _rule_matches_spell(rule, row, spell_name=row.printed_name)
    )


def static_cast_timing_permissions(
    host: StaticCastRuleHost,
    player: str,
    card: Any,
    *,
    face: Mapping[str, Any] | None = None,
) -> tuple[CastTimingPermission, ...]:
    rules = tuple(
        rule
        for rule in active_static_cast_rules(host)
        if rule.kind is StaticCastRuleKind.TIMING_PERMISSION
        and _scope_applies(rule, player)
        and _condition_applies(host, rule)
    )
    if not rules:
        return ()
    row = spell_query_result(host, card, face=face, casting_player=player)
    name = _announced_spell_name(face, row)
    enchant_spec = (
        host._compiled_enchant_spec(
            card,
            face_name=(str(face.get("name") or "") if face else None),
        )
        if any(rule.required_enchant_spec is not None for rule in rules)
        else None
    )
    return (
        (CastTimingPermission(),)
        if any(
            _rule_matches_spell(
                rule,
                row,
                spell_name=name,
                enchant_spec=enchant_spec,
            )
            for rule in rules
        )
        else ()
    )


def _static_cast_maximum_x(host, rules, player, card, face):
    scoped = tuple(rule for rule in rules if rule.condition in _MANA_VALUE_CAST_CONDITIONS and _scope_applies(rule, player))
    if not scoped:
        return None
    row = spell_query_result(host, card, face=face, casting_player=player)
    conditions = {rule.condition for rule in scoped if _rule_matches_spell(rule, row, spell_name=row.printed_name)}
    if not conditions:
        return None

    from ..rules.casting.face_queries import current_printed_cast_mana_cost
    from ..selection.exile_cast import mana_value_of_cost

    from ..compiled_cast_timing import ProspectiveMaskFace
    if isinstance(face, ProspectiveMaskFace):
        # The alternate payment is not a mana cost. No printed X survives.
        mana_cost = ""
    else:
        record = host.card_record(card)
        if record is None:
            return -1
        mana_cost = (
            face["mana_cost"] if face is not None and "mana_cost" in face
            else current_printed_cast_mana_cost(host, card, record)
        )
    base = mana_value_of_cost(mana_cost, x_value=0)
    per_x = mana_value_of_cost(mana_cost, x_value=1) - base
    if per_x and StaticCastCondition.NONCREATURE_MANA_COST_HAS_X in conditions:
        return -1

    maxima = [3] if StaticCastCondition.NONCREATURE_MANA_VALUE_AT_LEAST_FOUR in conditions else []
    if StaticCastCondition.CASTER_LAND_MANA_VALUE_LIMIT in conditions:
        from ..player_maximum import current_player_metric_values
        from ..player_maximum_model import LAND_COUNT_METRIC

        land_counts = dict(current_player_metric_values(
            host.state, LAND_COUNT_METRIC, public_object_resolver=host._public_object_query_result,
        ))
        if player not in land_counts:
            return -1
        maxima.append(land_counts[player])
    if not maxima:
        return None
    remaining = min(maxima) - base
    if remaining < 0:
        return -1
    return int(remaining // per_x) if per_x else None


def static_cast_maximum_x(host, player, card, *, face=None):
    return _static_cast_maximum_x(host, active_static_cast_rules(host), player, card, face)


def opponent_cast_x_permissions(host, player, card, *, face=None, active_rules=None, face_down=False):
    """Return which even and odd X values still produce a legal spell mana value."""
    rules = active_static_cast_rules(host) if active_rules is None else active_rules
    if not any(rule.condition is StaticCastCondition.EVEN_MANA_VALUE and _scope_applies(rule, player) for rule in rules):
        return None
    from ..battlefield_mana_value_query import is_even_mana_value
    from ..rules.casting.face_queries import current_printed_cast_mana_cost
    from ..selection.exile_cast import mana_value_of_cost

    if face_down:
        return False, False
    record = host.card_record(card)
    if record is None:
        return False, False
    cost = face["mana_cost"] if face is not None and "mana_cost" in face else current_printed_cast_mana_cost(host, card, record)
    return tuple(not is_even_mana_value(mana_value_of_cost(cost, x_value=value)) for value in (0, 1))


def static_cast_prohibition_reason(
    host: StaticCastRuleHost,
    player: str,
    card: Any,
    *,
    face: Mapping[str, Any] | None = None,
    x_value: int | None = None,
    x_unannounced: bool = False,
    face_down: bool = False,
) -> str | None:
    if split_second_is_active(host):return 'split_second'
    from ..compiled_cast_timing import ProspectiveMaskFace

    if face_down and not isinstance(face, ProspectiveMaskFace):
        # A lost prospective view must never fall back to the physical card.
        return "static_cast_prohibition"
    from ..rules.legendary_sorcery import VERSION_FIELD, missing_legendary_enabler, validate_version

    row = None
    if validate_version(getattr(host.state, VERSION_FIELD, None)) is not None:
        row = spell_query_result(host, card, face=face, casting_player=player)
        if missing_legendary_enabler(host, player, row):
            return "legendary_sorcery_missing_enabler"
    active_rules = active_static_cast_rules(host)
    x_permissions = opponent_cast_x_permissions(host, player, card, face=face, active_rules=active_rules, face_down=face_down)
    if x_permissions is not None and not (
        any(x_permissions) if x_unannounced else x_permissions[int(x_value or 0) % 2]
    ):
        return "static_cast_prohibition"
    maximum_x = _static_cast_maximum_x(host, active_rules, player, card, face)
    if maximum_x is not None and int(x_value or 0) > maximum_x:
        return "static_cast_prohibition"
    from ..rules.temporary_cast_restrictions import active_temporary_cast_restrictions,restriction_matches_spell
    temporary=active_temporary_cast_restrictions(host,player)
    rules = tuple(
        rule
        for rule in active_rules
        if rule.kind in {
            StaticCastRuleKind.CAST_PROHIBITION,
            StaticCastRuleKind.CAST_LIMIT,
        }
        and _scope_applies(rule, player)
        and _condition_applies(host, rule, player=player)
    )
    if not rules and not temporary:
        return None
    if row is None:
        row = spell_query_result(host, card, face=face, casting_player=player)
    if any(restriction_matches_spell(effect,row,origin=card.zone) for effect in temporary):return 'temporary_cast_prohibition'
    name = _announced_spell_name(face, row)
    for rule in rules:
        restriction = rule.player_restriction
        if restriction is not None:
            if not restriction.applies(actor=player, active_player=host.state.active_player,
                    source_controller=rule.source_controller,source_attached_creature=rule.source_attached_creature):
                continue
            if restriction.kind is StaticPlayerRestrictionKind.OPPONENT_NONHAND and card.zone == 'hand':
                continue
        if not _rule_matches_spell(rule, row, spell_name=name):
            continue
        if rule.linked_exile_names is not None:
            from ..carddb_characteristics import cast_spell_rules_names

            names = frozenset(cast_spell_rules_names(name, host.card_record(card)))
            if not rule.linked_exile_names.matches(host, names):
                continue
        if rule.origin_zones and card.zone not in rule.origin_zones:
            continue
        if rule.kind is StaticCastRuleKind.CAST_LIMIT:
            prior_casts = sum(
                getattr(event, "actor", None) == player
                and _history_event_matches_query(event, rule.spell_queries)
                for event in host._current_turn_history("spell_cast")
            )
            if prior_casts < 1:
                continue
        return (
            "static_cast_limit"
            if rule.kind is StaticCastRuleKind.CAST_LIMIT
            else "static_cast_prohibition"
        )
    return None


def _history_event_matches_query(
    event: Any,
    queries: tuple[ObjectQuerySpec, ...],
) -> bool:
    types = {str(value).casefold() for value in getattr(event, "types", ())}
    return any(
        set(query.types_all) <= types
        and (not query.types_any or bool(set(query.types_any).intersection(types)))
        and not set(query.excluded_types).intersection(types)
        and not query.subtypes_all
        and not query.subtypes_any
        and not query.excluded_subtypes
        for query in queries
    )


def static_stack_item_uncounterable(
    host: StaticCastRuleHost,
    item: Any,
) -> bool:
    uncounterable_rules = tuple(rule for rule in active_static_cast_rules(host)
                                if rule.kind is StaticCastRuleKind.UNCOUNTERABLE)
    if item.kind == "spell" and item.card_object_id:
        card = host.state.cards.get(item.card_object_id)
        if card is not None:
            protected = {rule.source_controller for rule in uncounterable_rules
                         if rule.condition is StaticCastCondition.OWN_CAST_MANA_VALUE_AT_LEAST_FIVE}
            if protected and any(
                event.actor in protected and event.object_incarnation == card.logical_object_id and event.amount >= 5
                for event in host._current_turn_history("spell_cast")
            ):
                return True
    rules = tuple(
        rule
        for rule in uncounterable_rules
        if rule.condition is not StaticCastCondition.OWN_CAST_MANA_VALUE_AT_LEAST_FIVE
        and _scope_applies(rule, item.controller)
        and (
            rule.condition is StaticCastCondition.CONTROLLED_CREATURE_POWER_AT_LEAST_FIVE
            or _condition_applies(host, rule)
        )
    )
    if not rules:
        return False
    if item.kind not in {"spell", "spell_copy"}:
        return any(rule.affects_abilities for rule in rules)
    if not item.card_object_id or item.card_object_id not in host.state.cards:
        return False
    card = host.state.cards[item.card_object_id]
    row = spell_query_result(host, card)
    return any(
        _rule_matches_spell(rule, row, spell_name=str(row.printed_name))
        and (
            rule.condition is not StaticCastCondition.CONTROLLED_CREATURE_POWER_AT_LEAST_FIVE
            or (row.effective_power is not None and row.effective_power >= 5)
        )
        for rule in rules
    )


__all__ = [
    "STATIC_CAST_LIMIT_HANDLER_ID",
    "STATIC_CAST_PROHIBITION_HANDLER_ID",
    "STATIC_CAST_RULE_EVENT",
    "STATIC_CAST_TIMING_HANDLER_ID",
    "STATIC_UNCOUNTERABLE_HANDLER_ID",
    "StaticCastCondition",
    "StaticCastPlayerScope",
    "StaticCastRule",
    "StaticCastRuleHandler",
    "StaticCastRuleKind",
    "active_static_cast_rules",
    "default_static_cast_rule_registry",
    "spell_query_result",
    "static_cast_prohibition_reason",
    "static_cast_timing_permissions",
    "static_stack_item_uncounterable",
]
