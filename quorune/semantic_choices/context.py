from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.influence import ChoiceKind, InfluenceChoice, opponents_for
from ..rules.influence_snapshot import InfluenceError, InfluenceSnapshot
from ..ring_model import RingBearerChoicePlan, RingStateError
from ..drawing.restrictions import DrawPermission
from ..object_query import ObjectQueryResult
from ..counter_permission import ALLOW_ALL_COUNTERS, CounterPermissionSnapshot, CounterPlacementFact
from ..life_gain_permission import ALLOW_ALL_LIFE_GAIN,LifeGainPermissionSnapshot
from ..semantic_runtime.context import SemanticSourceContext
from ..semantic_runtime.card_lookup import card_by_object_id_or_ref as _card_by_object_id_or_ref
from ..discard_effect_origin import DiscardEffectOrigin
from ..explore_action_model import explore_action_version
from ..dungeon_progress import DungeonJourney

ChoiceObjectView = ObjectQueryResult


@dataclass(frozen=True, slots=True)
class ChoiceStackView:
    ref: str
    controller: str
    label: str
    semantic_key: str
    targets: tuple[str | None, ...]
    modes: tuple[str, ...]
    target_groups: FrozenMap = field(default_factory=FrozenMap)
    target_snapshots: FrozenMap = field(default_factory=FrozenMap)
    copy_source: FrozenMap | None = None
    upkeep_player: str | None = None
    library_shuffle: FrozenMap | None = None
    kind: str | None = None
    copy_prohibited: bool = False
    announced_copy_scope: FrozenMap | None = None
    resolving_graveyard_original: bool = False
    owner_discover: tuple[str, int] | None = None
    x_value: int | None = None

    def __post_init__(self) -> None:
        if self.copy_source is not None and not isinstance(self.copy_source,FrozenMap):object.__setattr__(self,'copy_source',FrozenMap(self.copy_source))
        if not isinstance(self.target_groups, FrozenMap):
            object.__setattr__(
                self,
                "target_groups",
                FrozenMap(self.target_groups),
            )
        if not isinstance(self.target_snapshots, FrozenMap):
            object.__setattr__(self, "target_snapshots", FrozenMap(self.target_snapshots))


class ObjectRulesQuery(Protocol):
    def objects(
        self,
        *,
        zones: tuple[str, ...],
        owner: str | None = None,
        controller: str | None = None,
        include_phased_out: bool = False,
    ) -> tuple[ChoiceObjectView, ...]: ...

    def object(
        self,
        ref: str,
        *,
        zones: tuple[str, ...] | None = None,
    ) -> ChoiceObjectView | None: ...

    def public_exile_rules_names(self, ref: str) -> tuple[str, ...]: ...
    def resolving_library_rules_names(self, ref: str) -> tuple[str, ...]: ...


class StackRulesQuery(Protocol):
    def stack_object(
        self,
        ref: str,
        *,
        exclude_ref: str | None = None,
    ) -> ChoiceStackView | None: ...

    def stack_target_schema(
        self,
        stack_ref: str,
        *,
        actor: str,
    ) -> Mapping[str, Any] | None: ...

    def validate_stack_targets(
        self,
        stack_ref: str,
        submitted: Any,
        *,
        actor: str,
        target_schema: Mapping[str, Any],
    ) -> tuple[tuple[str, ...], Mapping[str, Any]]: ...

    def copied_target_snapshots(self, stack_ref: str, *, actor: str) -> Mapping[str, Any]: ...


class CostRulesQuery(Protocol):
    def cost_is_affordable(
        self,
        seat: str,
        requirements: Mapping[str, int],
    ) -> bool: ...

    def authorized_cast_options(self) -> tuple[Mapping[str, Any], ...]: ...

    def remaining_named_copy_choices(self) -> tuple[str, ...]: ...


class SemanticChoiceQuery(
    ObjectRulesQuery,
    StackRulesQuery,
    CostRulesQuery,
    Protocol,
):
    @property
    def rules_profile(self) -> str: ...

    @property
    def seats(self) -> tuple[str, ...]: ...

    @property
    def active_seats(self) -> tuple[str, ...]: ...

    @property
    def influence_snapshot(self) -> InfluenceSnapshot | None: ...

    @property
    def team_groups(self) -> tuple[tuple[str, ...], ...]: ...

    @property
    def resolution_source(self) -> SemanticSourceContext | None: ...

    @property
    def time_travel_subjects(self) -> tuple[tuple[str, str, int], ...]: ...

    @property
    def explore_action_version(self) -> int | None: ...

    @property
    def ward_discard_order_version(self) -> int | None: ...

    @property
    def explore_source_types(self) -> tuple[str, ...] | None: ...

    @property
    def shared_type_library_source(self): ...

    def life_gain_allowed(self,seat:str)->bool: ...

    def player_life(self, seat: str) -> int: ...

    def player_life_for_payment(self, seat: str) -> int: ...

    def player_counter(self, seat: str, counter: str) -> int: ...

    def player_counters(self, seat: str) -> Mapping[str, int]: ...

    def counter_placement_allowed(self, subject: str, counter: str, amount: int,
                                  *, subject_kind: str = 'permanent') -> bool: ...

    def library_refs(self, seat: str, *, top_first: bool) -> tuple[str, ...]: ...
    @property
    def manifest_dread_entry_prohibited(self) -> bool: ...
    @property
    def prohibited_library_entry_refs(self) -> frozenset[str]: ...
    def library_search_allowed(self,seat:str)->bool: ...
    def library_search_refs(self, seat: str) -> tuple[str, ...]: ...

    def mana_pool(self, seat: str) -> Mapping[str, int]: ...

    def canonical_card_name(self, submitted: str) -> str | None: ...

    def drawn_this_turn(self, seat: str) -> tuple[str, ...]: ...

    def drawn_hand_incarnations_this_turn(self, seat: str) -> tuple[str, ...] | None: ...

    def committed_discard_incarnations(self) -> tuple[str, ...]: ...

    def defined_discard_characteristic_incarnations(self) -> tuple[str, ...]: ...

    def opponent_cast_colors_this_turn(self, seat: str) -> tuple[str, ...]: ...

    def resolution_condition_matches(self, condition: Mapping[str, Any]) -> bool: ...

    def draw_permission(self, seat: str) -> DrawPermission: ...

    def choice_candidate_refs(self) -> tuple[str, ...]: ...

    def damage_source_candidate_refs(self) -> tuple[str, ...]: ...

    def token_creation_preview(self) -> tuple[Mapping[str, Any], ...]: ...

    @property
    def attacking_token_entry_allowed(self) -> bool: ...

    @property
    def attacking_card_entry_status(self) -> str | None: ...

    @property
    def revealed_card_entry_possible(self) -> bool: ...

    @property
    def damage_source_candidates_are_complete(self) -> bool: ...

    @property
    def turn_sequence(self) -> int: ...

    def ring_choice_plan(self, player: str) -> RingBearerChoicePlan: ...

    @property
    def land_entry_life_options(self) -> Mapping[str, int]: ...

    @property
    def land_entry_life_budget(self) -> int: ...

    @property
    def venture_journey(self) -> DungeonJourney | None: ...

    @property
    def venture_allowed(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class SnapshotSemanticChoiceQuery:
    """Immutable facts materialized by the engine for one choice operation."""

    seat_order: tuple[str, ...]
    active_order: tuple[str, ...]
    object_rows: tuple[ChoiceObjectView, ...] = ()
    stack_rows: tuple[ChoiceStackView, ...] = ()
    life_by_seat: FrozenMap = field(default_factory=FrozenMap)
    counters_by_seat: FrozenMap = field(default_factory=FrozenMap)
    libraries_by_seat: FrozenMap = field(default_factory=FrozenMap)
    mana_by_seat: FrozenMap = field(default_factory=FrozenMap)
    affordable_costs: frozenset[str] = frozenset()
    authorized_cast_option_rows: tuple[FrozenMap, ...] = ()
    named_copy_choices: tuple[str, ...] = ()
    canonical_names: FrozenMap = field(default_factory=FrozenMap)
    resolving_library_name_rows: FrozenMap = field(default_factory=FrozenMap)
    target_schemas: FrozenMap = field(default_factory=FrozenMap)
    validated_targets: FrozenMap = field(default_factory=FrozenMap)
    drawn_this_turn_by_seat: FrozenMap = field(default_factory=FrozenMap)
    drawn_hand_incarnations_by_seat: FrozenMap = field(default_factory=FrozenMap)
    opponent_cast_colors_by_seat: FrozenMap = field(default_factory=FrozenMap)
    draw_permissions_by_seat: FrozenMap = field(default_factory=FrozenMap)
    materialized_choice_candidates: tuple[str, ...] = ()
    materialized_damage_source_candidates: tuple[str, ...] | None = None
    materialized_token_creation_preview: tuple[FrozenMap, ...] = ()
    current_turn_sequence: int = 0
    committed_discard_ids: tuple[str, ...] = ()
    defined_discard_characteristic_ids: tuple[str, ...] = ()
    name_sticker_facts: FrozenMap = field(default_factory=FrozenMap)
    resolution_condition_facts: FrozenMap = field(default_factory=FrozenMap)
    rules_profile: str = ''
    library_search_allowed_by_seat: FrozenMap = field(default_factory=FrozenMap)
    counter_permissions: CounterPermissionSnapshot = ALLOW_ALL_COUNTERS
    ring_choice_plans: FrozenMap = field(default_factory=FrozenMap)
    resolution_source: SemanticSourceContext | None = None
    discard_effect_origin: DiscardEffectOrigin | None = None
    time_travel_subjects: tuple[tuple[str, str, int], ...] = ()
    explore_action_version: int | None = None
    explore_source_types: tuple[str, ...] | None = None
    shared_type_library_source: Any = None
    resolution_source_is_physical_card: bool | None = None
    apnap_order: tuple[str, ...] = ()
    discard_hand_inputs: FrozenMap | None = None
    attacking_token_entry_allowed: bool = False
    attacking_card_entry_status: str | None = None
    revealed_card_entry_possible: bool = True
    venture_journey: DungeonJourney | None = None
    venture_allowed: bool = True
    life_gain_permissions: LifeGainPermissionSnapshot = ALLOW_ALL_LIFE_GAIN
    ward_discard_order_version: int | None = None
    exile_offer_rule_names: FrozenMap = field(default_factory=FrozenMap)
    land_entry_life_options: FrozenMap = field(default_factory=FrozenMap)
    land_entry_life_budget: int = 0
    library_search_refs_by_seat: FrozenMap = field(default_factory=FrozenMap)
    manifest_dread_entry_prohibited: bool = False
    prohibited_library_entry_refs: frozenset[str] = frozenset()

    influence_snapshot: InfluenceSnapshot | None = None
    # VariantSpec.groups includes departed seats. Empty means free-for-all.
    team_groups: tuple[tuple[str, ...], ...] = ()
    # CR 701.34b: Two-Headed Giant shared-team poison pairs only.
    shared_poison_groups: tuple[tuple[str, ...], ...] = ()
    target_chooser: str | None = None
    reselection_candidates: FrozenMap | None = None

    def __post_init__(self) -> None:
        if self.team_groups or type(self.team_groups) is not tuple:
            if not self.seat_order:
                raise InfluenceError("Missing team seating")
            opponents_for(self.seat_order, self.seat_order[0], self.team_groups)
            if any(s not in self.seat_order for team in self.team_groups for s in team):
                raise InfluenceError("Unknown team member")
        if self.influence_snapshot is not None:
            ring = self.influence_snapshot
            if (type(ring) is not InfluenceSnapshot
                    or not set(self.active_order) <= set(ring.seats) <= set(self.seat_order)):
                raise InfluenceError("Invalid turn-start influence in semantic choice query")
            # A rotated starting point is harmless. A reversal changes the
            # 801.5c fallback even when every pairwise distance is unchanged.
            ordered = tuple(seat for seat in self.seat_order if seat in ring.seats)
            start = ordered.index(ring.seats[0])
            if ordered[start:] + ordered[:start] != ring.seats:
                raise InfluenceError("Inconsistent leftward seating")
            if self.target_chooser is not None and self.target_chooser not in self.active_order:
                raise InfluenceError("Unknown target chooser")
        if type(self.manifest_dread_entry_prohibited) is not bool:
            raise ValueError("Manifest Dread admission requires a boolean result")
        if type(self.attacking_token_entry_allowed) is not bool:
            raise ValueError('Attacking token entry fact must be boolean')
        if self.attacking_card_entry_status not in (None, 'missing', 'ordinary', 'attacking'):
            raise ValueError('Attacking card entry preview has an unknown result')
        if self.discard_hand_inputs is not None and not isinstance(self.discard_hand_inputs, FrozenMap):
            object.__setattr__(self, 'discard_hand_inputs', FrozenMap(self.discard_hand_inputs))
        if self.resolution_source_is_physical_card is not None and type(self.resolution_source_is_physical_card) is not bool:
            raise ValueError('Physical resolving-card facts must be boolean or absent')
        if self.shared_type_library_source is not None:
            from ..shared_creature_type_model import SharedCreatureTypeObject
            if not isinstance(self.shared_type_library_source, SharedCreatureTypeObject):
                raise ValueError("Shared-type library information requires its typed source snapshot")
        explore_action_version(self.explore_action_version)
        if self.explore_source_types is not None and (
            type(self.explore_source_types) is not tuple
            or any(type(value) is not str or not value or value != value.casefold()
                   for value in self.explore_source_types)
            or len(set(self.explore_source_types)) != len(self.explore_source_types)
        ):
            raise ValueError('Explore source types require immutable canonical terms or unavailable')
        if self.resolution_source is not None and not isinstance(self.resolution_source, SemanticSourceContext):
            raise ValueError('Choice resolution source requires an immutable typed snapshot')
        if not isinstance(self.life_gain_permissions,LifeGainPermissionSnapshot):
            raise ValueError('Choice life-gain permissions require an immutable typed snapshot')
        if not isinstance(self.counter_permissions, CounterPermissionSnapshot):
            raise ValueError('Choice counter permissions require an immutable typed snapshot')
        for field_name in (
            "life_by_seat",
            "counters_by_seat",
            "libraries_by_seat",
            "mana_by_seat",
            "canonical_names",
            "resolving_library_name_rows",
            "target_schemas",
            "validated_targets",
            "drawn_this_turn_by_seat",
            "drawn_hand_incarnations_by_seat",
            "opponent_cast_colors_by_seat",
            "draw_permissions_by_seat",
            "resolution_condition_facts",
            "name_sticker_facts",
            "library_search_allowed_by_seat",
            "library_search_refs_by_seat",
            "ring_choice_plans",
            "land_entry_life_options",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, FrozenMap):
                object.__setattr__(self, field_name, FrozenMap(value))
        object.__setattr__(
            self,
            "authorized_cast_option_rows",
            tuple(
                value if isinstance(value, FrozenMap) else FrozenMap(value)
                for value in self.authorized_cast_option_rows
            ),
        )
        object.__setattr__(
            self,
            "materialized_token_creation_preview",
            tuple(
                value if isinstance(value, FrozenMap) else FrozenMap(value)
                for value in self.materialized_token_creation_preview
            ),
        )

    @property
    def seats(self) -> tuple[str, ...]:
        return self.seat_order

    @property
    def active_seats(self) -> tuple[str, ...]:
        return self.active_order

    def ring_choice_plan(self, player: str) -> RingBearerChoicePlan:
        from .model import SemanticChoiceError
        try:
            plan = RingBearerChoicePlan.from_dict(thaw_value(self.ring_choice_plans[player]))
        except (KeyError, RingStateError) as exc:
            raise SemanticChoiceError('Prepared Ring choice facts are unavailable') from exc
        if plan.state.player != player:
            raise SemanticChoiceError('Ring choice player binding changed')
        return plan

    def objects(
        self,
        *,
        zones: tuple[str, ...],
        owner: str | None = None,
        controller: str | None = None,
        include_phased_out: bool = False,
    ) -> tuple[ChoiceObjectView, ...]:
        zone_set = frozenset(zones)
        return tuple(
            row
            for row in self.object_rows
            if row.zone in zone_set
            and (owner is None or row.owner == owner)
            and (controller is None or row.controller == controller)
            and (include_phased_out or not row.phased_out)
        )

    def object(
        self,
        ref: str,
        *,
        zones: tuple[str, ...] | None = None,
    ) -> ChoiceObjectView | None:
        zone_set = frozenset(zones or ())
        return next(
            (
                row
                for row in self.object_rows
                if row.ref == ref and (not zone_set or row.zone in zone_set)
            ),
            None,
        )

    def resolving_library_rules_names(self, ref: str) -> tuple[str, ...]:
        if ref not in self.resolving_library_name_rows:
            raise ValueError("The resolving reveal has no rules-name snapshot for this library card")
        return tuple(self.resolving_library_name_rows[ref])

    def public_exile_rules_names(self, ref: str) -> tuple[str, ...]:
        if ref not in self.exile_offer_rule_names:
            raise ValueError("The exile choice has no rules-name snapshot for this card")
        return tuple(self.exile_offer_rule_names[ref])

    def authorized_cast_options(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.authorized_cast_option_rows)

    def remaining_named_copy_choices(self) -> tuple[str, ...]:
        return self.named_copy_choices

    def life_gain_allowed(self,seat:str)->bool:
        return seat in self.active_seats and self.life_gain_permissions.allows_gain(seat)

    def counter_placement_allowed(self, subject: str, counter: str, amount: int,
                                  *, subject_kind: str = 'permanent') -> bool:
        if subject_kind == 'player':
            if subject not in self.active_seats:
                return False
            fact = CounterPlacementFact('player', subject, counter, amount)
        elif subject_kind == 'permanent':
            row = self.object(subject)
            if row is None or row.phased_out:
                return False
            fact = CounterPlacementFact('permanent', row.object_id, counter, amount,
                controller=row.controller if row.zone == 'battlefield' else None,
                zone=row.zone, types=row.types, logical_object_id=row.logical_object_id)
        else:
            raise ValueError('Unknown counter-placement choice subject kind')
        return self.counter_permissions.allows(fact)

    def stack_object(
        self,
        ref: str,
        *,
        exclude_ref: str | None = None,
    ) -> ChoiceStackView | None:
        return next(
            (
                row
                for row in self.stack_rows
                if row.ref == ref and row.ref != exclude_ref
            ),
            None,
        )

    def stack_target_schema(
        self,
        stack_ref: str,
        *,
        actor: str,
    ) -> Mapping[str, Any] | None:
        value = self.target_schemas.get(f"{actor}:{stack_ref}")
        return dict(value) if isinstance(value, Mapping) else None

    def validate_stack_targets(
        self,
        stack_ref: str,
        submitted: Any,
        *,
        actor: str,
        target_schema: Mapping[str, Any],
    ) -> tuple[tuple[str, ...], Mapping[str, Any]]:
        key = f"{actor}:{stack_ref}"
        value = self.validated_targets.get(key)
        if not isinstance(value, Mapping):
            raise ValueError("No target validation was materialized")
        targets = value.get("targets")
        groups = value.get("groups")
        if not isinstance(targets, tuple) or not isinstance(groups, Mapping):
            raise ValueError("Materialized target validation is malformed")
        if self.influence_snapshot is not None:
            chooser = self.target_chooser
            if chooser is None or actor not in self.active_order:
                raise InfluenceError("Limited target validation requires both participants")
            for ref in targets:
                if type(ref) is not str:
                    raise InfluenceError("Unknown limited range target")
                candidates = [
                    row for row in (*self.stack_rows, *self.object_rows) if row.ref == ref
                ]
                if ref in self.seat_order:
                    if candidates or ref not in self.active_order:
                        raise InfluenceError("Unavailable target")
                    kind, subject = ChoiceKind.TARGET_PLAYER, ref
                else:
                    if len(candidates) != 1:
                        raise InfluenceError("Unavailable target")
                    kind, subject = ChoiceKind.TARGET_OBJECT, candidates[0]
                if not InfluenceChoice(actor, chooser, kind).authorize(
                    self.influence_snapshot, subject,
                ):
                    raise InfluenceError("Unavailable target")
        return tuple(str(target) for target in targets), dict(groups)

    def copied_target_snapshots(self, stack_ref: str, *, actor: str) -> Mapping[str, Any]:
        value = self.validated_targets.get(f"{actor}:{stack_ref}")
        snapshots = value.get("snapshots") if isinstance(value, Mapping) else None
        if not isinstance(snapshots, Mapping):
            raise ValueError("Copied target identities were not materialized")
        return snapshots

    @staticmethod
    def _cost_key(seat: str, requirements: Mapping[str, int]) -> str:
        body = ",".join(
            f"{key}:{int(requirements[key])}"
            for key in sorted(requirements)
            if int(requirements[key])
        )
        return f"{seat}|{body}"

    def cost_is_affordable(
        self,
        seat: str,
        requirements: Mapping[str, int],
    ) -> bool:
        return self._cost_key(seat, requirements) in self.affordable_costs

    def player_life_for_payment(self, seat: str) -> int:
        total = self.player_life(seat)
        return total if self.life_gain_permissions.allows_loss(seat) else 0

    def player_life(self, seat: str) -> int:
        return int(self.life_by_seat[seat])

    def player_counter(self, seat: str, counter: str) -> int:
        counters = self.counters_by_seat.get(seat, FrozenMap())
        return int(counters.get(counter, 0)) if isinstance(counters, Mapping) else 0

    def player_counters(self, seat: str) -> Mapping[str, int]:
        counters = self.counters_by_seat.get(seat, FrozenMap())
        if not isinstance(counters, Mapping):
            return {}
        return {
            str(name): int(amount)
            for name, amount in counters.items()
            if int(amount) > 0
        }

    def library_refs(self, seat: str, *, top_first: bool) -> tuple[str, ...]:
        values = tuple(str(value) for value in self.libraries_by_seat.get(seat, ()))
        return tuple(reversed(values)) if top_first else values

    def additional_surveil_looks(self, seat: str) -> int:
        """Count effective mandatory grants only. Optional permissions need an earlier choice."""
        amounts = {
            "look at an additional card while you surveil": 1,
            "look at two additional cards while you surveil": 2,
        }
        return sum(
            amounts.get(keyword.casefold(), 0)
            for row in self.objects(zones=("battlefield",), controller=seat)
            for keyword in row.keywords
        )

    def library_search_allowed(self,seat:str)->bool:
        value=self.library_search_allowed_by_seat.get(seat,True)
        if type(value) is not bool:raise ValueError('Library search permission snapshot must be boolean')
        return value

    def library_search_refs(self, seat: str) -> tuple[str, ...]:
        return tuple(self.library_search_refs_by_seat[seat])

    def mana_pool(self, seat: str) -> Mapping[str, int]:
        value = self.mana_by_seat.get(seat, FrozenMap())
        return {key: int(amount) for key, amount in value.items()}

    def canonical_card_name(self, submitted: str) -> str | None:
        value = self.canonical_names.get(submitted.casefold())
        return str(value) if value is not None else None

    def drawn_this_turn(self, seat: str) -> tuple[str, ...]:
        return tuple(
            str(value)
            for value in self.drawn_this_turn_by_seat.get(seat, ())
        )

    def drawn_hand_incarnations_this_turn(self, seat: str) -> tuple[str, ...] | None:
        return self.drawn_hand_incarnations_by_seat.get(seat)

    def opponent_cast_colors_this_turn(self, seat: str) -> tuple[str, ...]:
        if seat not in self.seat_order:
            raise ValueError(f"Unknown seat {seat!r}")
        return tuple(
            str(value)
            for value in self.opponent_cast_colors_by_seat.get(seat, ())
        )

    def draw_permission(self, seat: str) -> DrawPermission:
        if seat not in self.seat_order:
            raise ValueError(f"Unknown seat {seat!r}")
        value = self.draw_permissions_by_seat.get(seat)
        if not isinstance(value, Mapping):
            raise ValueError(
                f"Draw permission was not materialized for {seat}"
            )
        return DrawPermission.from_dict(value)

    def choice_candidate_refs(self) -> tuple[str, ...]:
        return self.materialized_choice_candidates

    def committed_discard_incarnations(self) -> tuple[str, ...]:
        return self.committed_discard_ids

    def defined_discard_characteristic_incarnations(self) -> tuple[str, ...]:
        return self.defined_discard_characteristic_ids

    def damage_source_candidate_refs(self) -> tuple[str, ...]:
        return tuple(self.materialized_damage_source_candidates or ())

    def token_creation_preview(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(self.materialized_token_creation_preview)

    def resolution_condition_matches(self, condition: Mapping[str, Any]) -> bool:
        from ..util import stable_json

        matched = self.resolution_condition_facts.get(stable_json(condition))
        if type(matched) is not bool:
            raise ValueError("Public resolution condition was not materialized")
        return matched

    @property
    def damage_source_candidates_are_complete(self) -> bool:
        return self.materialized_damage_source_candidates is not None

    @property
    def turn_sequence(self) -> int:
        return self.current_turn_sequence


@dataclass(frozen=True, slots=True)
class SemanticChoiceContext:
    actor: str
    stack_ref: str
    stack_controller: str
    stack_label: str
    source_ref: str | None
    card_ref: str | None
    semantic_program_id: str
    semantic_program_version: int | None
    query: SemanticChoiceQuery
    source_logical_object_id: str | None = None
    source_object_id: str | None = None


def round_binding(query, stack, controller, program) -> tuple[ChoiceStackView | None, str | bool]:
    """Bind both round handlers to a single resolving snapshot, including copies."""
    from .defaults import round_source
    from .model import SemanticChoiceError
    from ..replacement.immutable import immutable_fingerprint

    row = round_source(query, stack, controller, program)
    origin = getattr(query, "resolution_source", None)
    if row is None:
        # Standalone rule queries have neither a stack nor a resolving origin.
        if origin is not None or getattr(query, "stack_rows", ()):
            raise SemanticChoiceError("Missing round source")
        return None, False
    if origin is not None and origin.stack_ref != stack:
        raise SemanticChoiceError("Wrong round origin")
    return row, immutable_fingerprint({
        "stack": (row.ref, row.kind, row.controller, row.semantic_key, row.label,
                  row.targets, row.modes, row.target_groups, row.target_snapshots,
                  row.copy_source, row.announced_copy_scope),
        "origin": None if origin is None else (
            origin.object_id, origin.logical_object_id, origin.card_ref,
        ),
    })


# Independent of the compiler schema and continuation envelope. V1 did
# not commit to the full private window or resolving incarnation.
PRIVATE_CHECKPOINT_VERSION = 2


def round_checkpoint(effect: Mapping[str, Any], program: tuple[str, int | None]) -> FrozenMap:
    from ..replacement.immutable import immutable_fingerprint

    # Corruption detection only. The host must still authenticate the saved state.
    state = {key: value for key, value in effect.items() if key != "_digest"}
    state["_checkpoint_version"] = PRIVATE_CHECKPOINT_VERSION
    # The engine stores a missing program as an empty string on the frame
    # and None on the original query. Bind both to the same absent ID.
    program_id, version = program
    identity = (None if program_id == "" else program_id, version)
    digest = immutable_fingerprint({"program": identity, "state": state})
    return FrozenMap({**state, "_digest": digest})


def require_private_checkpoint(saved):
    from .model import SemanticChoiceError

    version = saved.get("_checkpoint_version")
    if type(version) is not int or version != PRIVATE_CHECKPOINT_VERSION:
        raise SemanticChoiceError("Unsupported private checkpoint version")


def round_answer(response, choice):
    """Read only the answer field of the current projected round action."""
    from .model import SemanticChoiceError

    identifiers = ("action", "action_id", "id")
    allowed = {choice.field_name, *identifiers, "a", "cap", "reason", "plan",
               "next", "choice_schema", "label"}
    if (not isinstance(response, Mapping) or set(response) - allowed
            or any(response.get(key, "choose") != "choose" for key in identifiers)
            or ("choice_schema" in response and response["choice_schema"] != choice.choice_schema())):
        raise SemanticChoiceError("Unexpected round action or stale choice schema")
    return response.get(choice.field_name)


def shared_resolve_choice_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    """Fill the missing legacy choice source identifier through the existing card lookup."""
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref

def shared_host_from_context_29cd3880(context: Any) -> Any:
    query = getattr(context, "query", None)
    if query is not None:
        host = getattr(query, "host", None)
        if host is not None:
            return host
    return getattr(context, "host", None)

def shared_is_targetable_by_9f2f4d26(row: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True

def shared_row_mana_value_01e1a63a(row: Any) -> int:
    raw = row.mana_value
    if type(raw) is int:
        return max(0, raw)
    if type(raw) is float:
        return max(0, int(raw))
    return 0

def shared_eligible_graveyard_creature_candidates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)

def shared_resolve_typed_candidate_row(
    query: Any,
    player: str,
    ref: str,
    expected_logical: Any,
    *,
    zones: tuple[str, ...],
    required_type: str,
) -> Any | None:
    row = query.object(ref, zones=zones)
    if (
        row is None
        or row.owner != player
        or row.logical_object_id != expected_logical
        or required_type not in {str(t).casefold() for t in row.types}
    ):
        return None
    return row
