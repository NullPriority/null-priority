from __future__ import annotations

from ..apnap_object_payment import (
    DECLINED_LIFE_LOSS, ORDER_GRAVEYARD_ARRIVALS, OTHER_PLAYER_SACRIFICE_SCOPE,
    object_payment_cardinalities,
)

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Callable, Mapping, Protocol, Sequence

from ..errors import GameRuleError
from ..target_cardinality import TargetCardinalityError, ordered_selected_players
from ..library_order_model import HAND_TOP_APNAP_RESULT, HAND_TOP_FIRST, is_affected_hand_top_choice
from ..linked_exile_return_model import (
    LINKED_ABILITY_TIMING, LINKED_EXILE_RETURN_OPERATION, LINKED_FADING_EXILE_VERSION, LINKED_FADING_HAND_BINDING,
    LinkedExileReturnSpec, LinkedFadingScope,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..object_query import object_matches_query, object_query_result
from ..power_sacrifice_model import (
    ATTACK_SACRIFICE_STAT_FIELD, CONTROLLER_SACRIFICE_LIFE_FIELD, ENTRY_SACRIFICE_POWER_DRAW_FIELD,
    ENTRY_SACRIFICE_POWER_TREASURE_FIELD,
    GREATEST_POWER_SACRIFICE_FIELD, GREATEST_POWER_SACRIFICE_INCARNATIONS,
)
from ..public_characteristic_aggregates import greatest_power_creatures
from ..public_quantity_reductions import public_mana_value
from ..rules.counted_sacrifice_tokens import COUNTED_SACRIFICE_TOKEN_FIELD, counted_sacrifice_token_commit_fields
from ..rules.ordered_opponent_creature_sacrifice import ordered_opponent_sacrifice_commit_fields
from ..rules.any_number_sacrifice import (
    ANY_NUMBER_SACRIFICE_FIELD, any_number_sacrifice_commit_fields, any_number_sacrifice_count,
    any_number_sacrifice_row_matches,
    zero_land_sacrifice_search,
    zero_sacrifice_search_effects,
)
from ..rules.target_sacrifice_toughness import TARGET_SACRIFICE_TOUGHNESS_FIELD
from ..rules.opponent_caster_discard_payment import uses_caster_discard_payment
from ..rules.selected_discard_draw import SELECTED_DISCARD_DRAW_FIELD, selected_discard_draw_followup
from ..rules.apnap_counter_attack_truce import FIELD as COUNTER_TRUCE, INCARNATIONS as COUNTER_TRUCE_INCARNATIONS
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.counter_marked_keep import KEEP_COUNTER_COHORT, KEEP_COUNTER_FIELD, keep_counter_followups
from ..rules.keep_three_sacrifice import (
    KEEP_THREE_OFFERED_FIELD, KEEP_THREE_SACRIFICE_FIELD, KEEP_UP_TO_TWO_OFFERED_FIELD,
    KEEP_UP_TO_TWO_SACRIFICE_FIELD, unkept_permanents_in_apnap_order,
)
from ..semantic_choices.apnap_commit import APNAP_OBJECT_COMMIT_OPERATION
from ..rules.opponent_blight import uses_opponent_blight
from .opponent_blight import (
    OPPONENT_BLIGHT_INCARNATIONS, apply_opponent_blight_choices,
    opponent_blight_candidates, validate_opponent_blight_choice,
)
from .apnap_contract import (
    bind_most_lands_sacrifice_players, sacrifice_life_commit_fields, greatest_power_sacrifice_players, is_typed_hand_exile,
    sacrifice_can_decline, revalidate_sacrifice_incarnations, revalidate_ordered_hand_choices,
    caster_discard_player_for_choice, validate_apnap_choice_effect,
)
from ..rules.shared_type_sacrifice import SHARED_TYPE_SACRIFICE
from .shared_type_sacrifice import shared_sacrifice_followup
from .fractional_counts import seal_fractional_counts, apnap_required_count
from .alternative_discard import alternative_discard_options,validate_alternative_discard_choice
from ..alternative_discard_model import alternative_discard_count
from .model import (
    SelectionContract,
    SelectionContinuation,
    SelectionModelError,
    decode_selection_continuation,
)


APNAP_OPERATION_ID = "selection.nontarget.apnap.v1"
APNAP_MULTI_CLAUSE_OPERATION_ID = "selection.nontarget.apnap.multi_clause.v1"
APNAP_RELATIVE_ORDER_OPERATION_ID = "selection.nontarget.apnap.relative_order.v1"
RESOLVED_RELATIVE_ORDER_CONTEXT = "resolved_relative_action_order"


# ---------------------------------------------------------------------------
# CR 608.2e — multi-sentence APNAP-collect -> simultaneous-apply -> stabilize
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ApnapClauseSpec:
    """One sentence/clause of a multi-step multiplayer resolution (CR 608.2e)."""

    clause_id: str
    effect: FrozenMap

    def __post_init__(self) -> None:
        if type(self.clause_id) is not str or not self.clause_id.strip():
            raise GameRuleError("APNAP clause_id must be a nonempty string")
        if not isinstance(self.effect, Mapping):
            raise GameRuleError(f"APNAP clause {self.clause_id!r} effect must be a mapping")
        if not self.effect.get("op"):
            raise GameRuleError(f"APNAP clause {self.clause_id!r} effect must declare 'op'")
        object.__setattr__(self, "effect", FrozenMap(thaw_value(self.effect)))

    def to_dict(self) -> dict[str, Any]:
        return {"clause_id": self.clause_id, "effect": thaw_value(self.effect)}


@dataclass(frozen=True, slots=True)
class MultiClauseApnapPlan:
    """Ordered sequence of multi-player clauses executed under CR 608.2e."""

    clauses: tuple[ApnapClauseSpec, ...]

    def __post_init__(self) -> None:
        clauses = tuple(self.clauses)
        if not clauses:
            raise GameRuleError("Multi-clause APNAP plan requires at least one clause")
        seen: set[str] = set()
        for clause in clauses:
            if not isinstance(clause, ApnapClauseSpec):
                raise GameRuleError("Multi-clause APNAP plan expects ApnapClauseSpec entries")
            if clause.clause_id in seen:
                raise GameRuleError(f"Duplicate APNAP clause_id {clause.clause_id!r}")
            seen.add(clause.clause_id)
        object.__setattr__(self, "clauses", clauses)

    @classmethod
    def from_clauses(
        cls,
        clauses: Sequence[ApnapClauseSpec | Mapping[str, Any]],
    ) -> "MultiClauseApnapPlan":
        if not isinstance(clauses, (tuple, list)) or not clauses:
            raise GameRuleError("Multi-clause APNAP execution requires a nonempty clause sequence")
        specs: list[ApnapClauseSpec] = []
        for idx, raw in enumerate(clauses):
            if isinstance(raw, ApnapClauseSpec):
                specs.append(raw)
            elif isinstance(raw, Mapping):
                specs.append(ApnapClauseSpec(clause_id=f"clause_{idx + 1}", effect=FrozenMap(dict(raw))))
            else:
                raise GameRuleError(f"Invalid APNAP clause at index {idx}")
        return cls(clauses=tuple(specs))

    def to_effects(self) -> list[dict[str, Any]]:
        return [thaw_value(clause.effect) for clause in self.clauses]


def execute_multi_clause_apnap(
    clauses: Sequence[Any],
    *,
    apnap_order_fn: Callable[[], Sequence[str]],
    collect_fn: Callable[[Any, str, Mapping[str, Any]], Any],
    apply_simultaneous_fn: Callable[[Any, Mapping[str, Any]], None],
    stabilize_fn: Callable[[Any], None] | None = None,
) -> list[dict[str, Any]]:
    """Run CR 608.2e: for each clause in order, collect in APNAP order,
    apply simultaneously, stabilize state, then advance to the next clause.

    Returns a trace list recording each clause's ``player_order`` and collected
    ``choices`` so callers can assert ordering and post-stabilization dependence.
    """
    if not isinstance(clauses, (tuple, list)) or not clauses:
        raise GameRuleError("execute_multi_clause_apnap requires a nonempty sequence of clauses")
    trace: list[dict[str, Any]] = []
    for clause in clauses:
        order = list(apnap_order_fn())
        if len(order) != len(set(order)) or any(type(seat) is not str or not seat for seat in order):
            raise GameRuleError("APNAP order must contain distinct nonempty player seats")
        collected: dict[str, Any] = {}
        for seat in order:
            collected[seat] = collect_fn(clause, seat, dict(collected))
        apply_simultaneous_fn(clause, collected)
        if stabilize_fn is not None:
            stabilize_fn(clause)
        trace.append({"clause": clause, "player_order": order, "choices": dict(collected)})
    return trace


# ---------------------------------------------------------------------------
# CR 608.2f — simultaneous vs individual processing & relative controller order
# ---------------------------------------------------------------------------


class MultiObjectProcessingMode(str, Enum):
    """Explicit declaration of whether a multi-player/multi-object action is
    processed simultaneously or individually (CR 608.2f)."""

    SIMULTANEOUS = "simultaneous"
    INDIVIDUAL = "individual"


@dataclass(frozen=True, slots=True)
class ActionProcessingDeclaration:
    """CR 608.2f processing declaration for an effect on multiple subjects."""

    mode: MultiObjectProcessingMode
    non_simultaneous_reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.mode, MultiObjectProcessingMode):
            try:
                mode = MultiObjectProcessingMode(self.mode)
            except (TypeError, ValueError) as exc:
                raise GameRuleError(
                    f"Invalid processing_mode {self.mode!r}; expected 'simultaneous' or 'individual'"
                ) from exc
            object.__setattr__(self, "mode", mode)
        if self.mode is MultiObjectProcessingMode.INDIVIDUAL:
            if type(self.non_simultaneous_reason) is not str or not self.non_simultaneous_reason.strip():
                raise GameRuleError(
                    "Individual (nonsimultaneous) processing requires a nonempty non_simultaneous_reason"
                )
        elif self.non_simultaneous_reason is not None:
            raise GameRuleError(
                "Simultaneous processing must not specify a non_simultaneous_reason"
            )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"processing_mode": self.mode.value}
        if self.non_simultaneous_reason is not None:
            result["non_simultaneous_reason"] = self.non_simultaneous_reason
        return result

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ActionProcessingDeclaration":
        if not isinstance(data, Mapping):
            raise GameRuleError("Action processing declaration must be a mapping")
        return cls(
            mode=data.get("processing_mode", MultiObjectProcessingMode.SIMULTANEOUS.value),
            non_simultaneous_reason=data.get("non_simultaneous_reason"),
        )


def declare_action_processing(effect: Mapping[str, Any]) -> ActionProcessingDeclaration:
    """Read or default an instruction's CR 608.2f simultaneous-vs-individual mode.

    Per CR 608.2f, multi-player/multi-object actions default to simultaneous
    processing unless explicitly declared ``individual`` with a reason.
    """
    if not isinstance(effect, Mapping):
        raise GameRuleError("Effect must be a mapping to declare processing mode")
    return ActionProcessingDeclaration.from_dict(effect)


@dataclass(frozen=True, slots=True)
class AffectedActionSubject:
    """One player or object affected by a nonsimultaneous CR 608.2f action."""

    ref: str
    affected_player: str
    kind: str = "object"

    def __post_init__(self) -> None:
        if type(self.ref) is not str or not self.ref:
            raise GameRuleError("AffectedActionSubject ref must be a nonempty string")
        if type(self.affected_player) is not str or not self.affected_player:
            raise GameRuleError("AffectedActionSubject affected_player must be a nonempty seat")
        if self.kind not in ("player", "object"):
            raise GameRuleError(f"AffectedActionSubject kind must be 'player' or 'object', got {self.kind!r}")

    def to_dict(self) -> dict[str, str]:
        return {"ref": self.ref, "affected_player": self.affected_player, "kind": self.kind}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AffectedActionSubject":
        if not isinstance(data, Mapping):
            raise GameRuleError("AffectedActionSubject payload must be a mapping")
        return cls(
            ref=data.get("ref"),
            affected_player=data.get("affected_player"),
            kind=data.get("kind", "object"),
        )


def group_affected_subjects_by_apnap(
    subjects: Sequence[AffectedActionSubject],
    apnap_order: Sequence[str],
) -> list[tuple[str, tuple[AffectedActionSubject, ...]]]:
    """Group affected players/objects by ``affected_player`` in primary APNAP order.

    Eliminated players absent from ``apnap_order`` are skipped. Duplicate subject
    references are rejected with ``GameRuleError``.
    """
    order = list(apnap_order)
    if len(order) != len(set(order)) or any(type(seat) is not str or not seat for seat in order):
        raise GameRuleError("APNAP order must contain distinct nonempty player seats")
    seen_refs: set[str] = set()
    buckets: dict[str, list[AffectedActionSubject]] = {seat: [] for seat in order}
    for subject in subjects:
        if not isinstance(subject, AffectedActionSubject):
            raise GameRuleError("Expected AffectedActionSubject entries")
        if subject.ref in seen_refs:
            raise GameRuleError(f"Duplicate affected subject reference {subject.ref!r}")
        seen_refs.add(subject.ref)
        if subject.affected_player in buckets:
            buckets[subject.affected_player].append(subject)
    return [(seat, tuple(buckets[seat])) for seat in order if buckets[seat]]


def pending_relative_order_groups(
    subjects: Sequence[AffectedActionSubject],
    apnap_order: Sequence[str],
) -> list[tuple[str, tuple[AffectedActionSubject, ...]]]:
    """Return APNAP buckets with >1 subject needing resolving-controller ordering."""
    return [
        (seat, group)
        for seat, group in group_affected_subjects_by_apnap(subjects, apnap_order)
        if len(group) > 1
    ]


def resolve_relative_action_order(
    subjects: Sequence[AffectedActionSubject],
    *,
    apnap_order: Sequence[str],
    controller_orders: Mapping[str, Sequence[str]] | None = None,
) -> tuple[AffectedActionSubject, ...]:
    """Resolve CR 608.2f individual processing order: primary APNAP order over
    affected players, secondary resolving-controller relative order within each
    affected player's subjects (player and/or objects they control).
    """
    groups = group_affected_subjects_by_apnap(subjects, apnap_order)
    if controller_orders is not None and not isinstance(controller_orders, Mapping):
        raise GameRuleError("controller_orders must be a mapping")
    ordered: list[AffectedActionSubject] = []
    for seat, bucket in groups:
        if len(bucket) == 1 or controller_orders is None or seat not in controller_orders:
            ordered.extend(bucket)
            continue
        submitted = controller_orders[seat]
        by_ref = {item.ref: item for item in bucket}
        if (
            not isinstance(submitted, (tuple, list))
            or len(submitted) != len(bucket)
            or any(type(ref) is not str for ref in submitted)
            or set(submitted) != set(by_ref)
        ):
            raise GameRuleError(
                f"Relative order for {seat!r} must be an exact permutation of {sorted(by_ref)}"
            )
        ordered.extend(by_ref[ref] for ref in submitted)
    return tuple(ordered)


def read_resolved_relative_action_order(
    item: Any,
) -> tuple[AffectedActionSubject, ...] | None:
    """Read a CR 608.2f sealed relative action order from a StackItem context."""
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping) or RESOLVED_RELATIVE_ORDER_CONTEXT not in context:
        return None
    raw = context[RESOLVED_RELATIVE_ORDER_CONTEXT]
    if not isinstance(raw, (list, tuple)):
        raise GameRuleError("Sealed relative action order must be a sequence")
    subjects = tuple(AffectedActionSubject.from_dict(entry) for entry in raw)
    refs = [entry.ref for entry in subjects]
    if len(refs) != len(set(refs)):
        raise GameRuleError("Sealed relative action order contains duplicate subjects")
    return subjects


def _retention_cohort_field(effect):
    if KEEP_COUNTER_FIELD in effect:
        return KEEP_COUNTER_COHORT
    if KEEP_THREE_SACRIFICE_FIELD in effect:
        return KEEP_THREE_OFFERED_FIELD
    if KEEP_UP_TO_TWO_SACRIFICE_FIELD in effect:
        return KEEP_UP_TO_TWO_OFFERED_FIELD
    return None


class ApnapChoiceHost(Protocol):
    state: Any
    active_seats: Sequence[str]
    permissions: Any

    def apnap_order(self) -> list[str]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


def _private_apnap_choice(effect: Mapping[str, Any]) -> bool:
    # Legacy unfiltered choices may omit the visibility flag. A missing
    # flag must never publish a hand or library reference to the next seat.
    return effect.get("zone") in ("hand", "library") or bool(effect.get("hidden"))


def _has_hand_obligations(effect):
    return "discard_obligations" in effect or "exile_obligations" in effect


class ApnapChoiceOwnerMixin:
    """Own ordered multiplayer collection and simultaneous choice commit."""

    def _apnap_private_snapshot(
        self, state: Mapping[str, Any], actor: str, legal_refs: Sequence[str],
    ) -> dict[str, list[str]]:
        """Bind face-down choices and the current offer to zone incarnations."""
        zone = state["effect"].get("zone")
        if zone not in ("hand", "library"):
            return {}
        snapshot = {}
        for seat, refs in (*state["selected"].items(), (actor, legal_refs)):
            if not isinstance(refs, (tuple, list)) or any(type(ref) is not str for ref in refs):
                raise GameRuleError("Malformed private APNAP choice")
            cards = {
                card.ref: card.logical_object_id
                for oid in self.state.players[seat].zones[zone]
                if (card := self.state.cards[oid]).zone == zone and card.owner == seat
            }
            if len(set(refs)) != len(refs) or any(ref not in cards for ref in refs):
                raise GameRuleError("Invalid private APNAP choice")
            snapshot[seat] = [cards[ref] for ref in refs]
        return snapshot

    def _apnap_selection_continuation(
        self,
        *,
        actor: str,
        state: Mapping[str, Any],
        legal_refs: tuple[str, ...],
    ) -> SelectionContinuation:
        resume = dict(state.get("resume") or {})
        stack_ref = str(resume.get("stack_ref") or "") or None
        item = next(
            (
                candidate
                for candidate in self.state.stack
                if candidate.ref == stack_ref
            ),
            None,
        )
        source_ref = self._stack_source_ref(item) if item is not None else None
        effect = dict(state.get("effect") or {})
        private_snapshot = (self._discard_bindings(state) if _has_hand_obligations(effect)
                            else self._apnap_private_snapshot(state, actor, legal_refs))
        return SelectionContinuation(
            contract=SelectionContract.NONTARGET_CHOICE,
            operation_id=APNAP_OPERATION_ID,
            actor=actor,
            state_revision=self.state.revision,
            stack_ref=stack_ref,
            source_ref=source_ref,
            visibility="actor_private" if _private_apnap_choice(effect) else "public",
            payload=FrozenMap(
                {
                    "choice_state": dict(state),
                    "legal_refs": legal_refs,
                    **({"private_incarnations": private_snapshot} if private_snapshot else {}),
                }
            ),
        )

    def _choice_options(self, seat: str, effect: Mapping[str, Any], *, resume=None) -> list[str]:
        from ..sacrifice_prohibition_model import sacrifice_is_prohibited
        from ..semantic_runtime.triggered_token_movement import capture_triggered_token_move_cause, denies_triggered_token_move
        from ..zone_trigger_events import ZoneTransitionKind

        from ..rules.opponent_exile_greatest_mv import (
            FIELD as OPP_EXILE_MV_FIELD,
            select_greatest_mv_candidates,
        )
        if OPP_EXILE_MV_FIELD in effect:
            return list(select_greatest_mv_candidates(self, seat)[0])
        if uses_opponent_blight(effect):
            return list(opponent_blight_candidates(self, seat))
        sacrifice = (effect.get("then") == "sacrifice"
                     and not {KEEP_COUNTER_FIELD, KEEP_UP_TO_TWO_SACRIFICE_FIELD} & effect.keys())
        zone = str(effect.get("zone") or "battlefield")
        exile = effect.get("then") == "exile" and zone == "battlefield"
        stack_ref = (resume or {}).get("stack_ref")
        mover = next((item for item in self.state.stack if item.ref == stack_ref), None) if stack_ref else None
        cause = capture_triggered_token_move_cause(self, mover, seat) if sacrifice or exile else None

        def prohibited(card):
            if sacrifice_is_prohibited(self.state, card) and sacrifice:
                return True
            return denies_triggered_token_move(self, card, "exile" if exile else "graveyard",
                ZoneTransitionKind.SACRIFICE if sacrifice else ZoneTransitionKind.ORDINARY, cause)

        raw_predicate = effect.get("predicate")
        predicate: ObjectQuerySpec | None = None
        if raw_predicate is not None:
            try:
                predicate = ObjectQuerySpec.from_dict(raw_predicate)
            except (ObjectQueryError, TypeError) as exc:
                raise GameRuleError(str(exc)) from exc
            if (
                predicate.zones not in {(), (zone,)}
                or predicate.owner is not None
                or predicate.controller is not None
                or predicate.known_to_actor is not None
                or predicate.exclude_ref is not None
                or predicate.include_phased_out
            ):
                raise GameRuleError(
                    "APNAP object choices require a controller-bound "
                    "zone predicate"
                )
            predicate = replace(
                predicate,
                zones=(zone,),
                controller=seat if zone in ("battlefield", "stack") else None,
                owner=None if zone in ("battlefield", "stack") else seat,
            )
        card_type = str((effect.get("filter") or {}).get("type") or "").casefold()
        controller_only = bool((effect.get("filter") or {}).get("controlled", True))
        candidates: list[str] = []
        greatest = effect.get(GREATEST_POWER_SACRIFICE_FIELD)
        greatest_rows = [] if GREATEST_POWER_SACRIFICE_FIELD in effect else None
        rank_mana_value = isinstance(greatest, Mapping) and greatest.get("schema_version") in {3, 5}
        mana_values: dict[str, int] = {}
        excluded_ref = str(effect.get("exclude_ref") or "")
        if COUNTER_TRUCE in effect:
            from ..semantic_runtime.counter_permissions import collect_counter_permissions, allows_counter_placement_on_card
            counter_permissions = collect_counter_permissions(self)
        for object_id in self.state.players[seat].zones.get(zone, []):
            card = self.state.cards[object_id]
            if (sacrifice or exile) and greatest_rows is None and prohibited(card):
                continue
            if excluded_ref and card.ref == excluded_ref:
                continue
            if controller_only and zone == "battlefield" and card.controller != seat:
                continue
            if card_type and card_type not in str(self._effective_card_data(card).get("type_line") or "").casefold():
                continue
            if predicate is not None:
                effective = self._effective_card_data(card)
                types, subtypes, supertypes = self._type_parts(
                    str(effective.get("type_line") or "")
                )
                row = object_query_result(
                    card,
                    effective,
                    type_parts=(types, subtypes, supertypes),
                    known_to_actor=True,
                    attached_to_ref=(
                        self.state.cards[card.attached_to].ref
                        if card.attached_to in self.state.cards
                        else None
                    ),
                    entered_this_turn=(
                        card.zone == "battlefield"
                        and card.entered_battlefield_turn_sequence > 0
                        and card.entered_battlefield_turn_sequence
                        == self.state.turn_sequence
                    ),
                )
                if not object_matches_query(row, predicate) or not any_number_sacrifice_row_matches(effect, row):
                    continue
                if COUNTER_TRUCE in effect and not allows_counter_placement_on_card(
                    self, card, "+1/+1", 2, permissions=counter_permissions, effective=effective,
                ):
                    continue
                if greatest_rows is not None:
                    greatest_rows.append(row)
                    if rank_mana_value:
                        try:
                            mana_values[row.ref] = public_mana_value(effective)
                        except ValueError as exc:
                            raise GameRuleError(str(exc)) from exc
            candidates.append(card.ref)
        if greatest_rows is None:
            return candidates
        try:
            if rank_mana_value and greatest.get('schema_version') == 5:
                from ..rules.targeted_greatest_mana_sacrifice import ranked_references
                return list(ranked_references(greatest_rows,mana_values,
                    lambda row: (sacrifice or exile) and prohibited(self.state.cards[row.object_id])))
            if rank_mana_value:
                maximum = max(mana_values.values(), default=None)
                ranked = (row for row in greatest_rows if mana_values[row.ref] == maximum)
            else:
                ranked = greatest_power_creatures(greatest_rows)
            # A prohibition removes a top option after ranking, never promotes a lower one.
            return [row.ref for row in ranked
                    if not (sacrifice or exile) or not prohibited(self.state.cards[row.object_id])]
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc

    def _hand_obligation_cursor(self, state):
        """Replay only decisions, deriving the next obligation from the original clause."""
        effect = state["effect"]
        seats = self._apnap_round_players(effect, state["resume"])
        action = effect.get("then")
        field = "exile_obligations" if action == "exile" else "discard_obligations"
        rows = effect.get(field)
        if (action not in ("discard", "exile") or effect.get("zone") != "hand"
                or type(effect.get("count")) is not int or effect["count"] != 1
                or type(effect.get("fixed_order", False)) is not bool
                or set(effect) - {"op", "then", "zone", "count", "players", "actor", "hidden",
                                  field, "fixed_order", "prompt"}
                or not isinstance(rows, (list, tuple)) or not rows):
            raise GameRuleError("Invalid simultaneous hand clause")
        pending = {}
        for row in rows:
            if (not isinstance(row, Mapping) or set(row) - {"id", "seat", "after"}
                    or type(row.get("id")) is not str or not row["id"] or row["id"] in pending
                    or row.get("seat") not in seats
                    or ("after" in row and (type(row["after"]) is not str or row["after"] not in pending))):
                raise GameRuleError("Invalid hand obligation")
            pending[row["id"]] = row
        if {row["seat"] for row in rows} != set(seats):
            raise GameRuleError("Hand obligation seats changed")
        selected = {seat: [] for seat in seats}
        hands = {seat: self._choice_options(seat, effect, resume=state["resume"]) for seat in seats}
        replies = iter(state["discard_replies"])
        activated = set()
        cursor = None
        while pending:
            available = [key for key, row in pending.items()
                         if "after" not in row or row["after"] in activated]
            if not available:
                break
            seat = next(s for s in seats if any(pending[key]["seat"] == s for key in available))
            ids = [key for key in available if pending[key]["seat"] == seat]
            if not hands[seat]:
                for key in ids:
                    del pending[key]
                continue
            key = ids[0]
            if len(ids) > 1 and not effect.get("fixed_order"):
                key = next(replies, None)
                if key is None:
                    cursor = (seat, f"Choose the next {action}", ids)
                    break
                if key not in ids:
                    raise GameRuleError("Invalid hand order")
            ref = next(replies, None)
            if ref is None:
                cursor = (seat, f"Choose a card for {key}", hands[seat])
                break
            if ref not in hands[seat]:
                raise GameRuleError("Invalid hand selection")
            hands[seat].remove(ref)
            selected[seat].append(ref)
            activated.add(key)
            del pending[key]
        if list(replies):
            raise GameRuleError("Unexpected hand replies")
        return seats, selected, cursor

    def _issue_hand_obligation_cursor(self, state):
        seats, selected, cursor = self._hand_obligation_cursor(state)
        if cursor is None:
            self._apply_apnap_choices({**state, "selected": selected, "player_order": seats, "queue": []})
            return
        seat, prompt, options = cursor
        self.permissions.issue(
            kind="choice.apnap", role="pilot", actors=[seat], allowed_actions=["choose"],
            payload_by_actor={seat: {"prompt": prompt, "count": 1, "options": options,
                                     "prior_public_choices": {}}},
            continuation={"selection": self._apnap_selection_continuation(
                actor=seat, state=state, legal_refs=tuple(options),
            ).to_dict()},
        )

    def _discard_bindings(self, state):
        hands = {s: self._choice_options(s, state["effect"], resume=state["resume"])
                 for s in self._apnap_round_players(state["effect"], state["resume"])}
        return {
            seat: self._apnap_private_snapshot({**state, "selected": {}}, seat, refs)[seat]
            for seat, refs in hands.items()
        }

    def _issue_apnap_choice(self, *, effect: Mapping[str, Any], continuation: Mapping[str, Any]) -> None:
        from ..rules.fixed_opponent_land_search import uses_opponent_land_search
        from ..rules.colored_permanent_sacrifice import uses_all_colored_sacrifice
        from ..rules.created_token_fights import uses_created_token_fights
        from ..rules.apnap_library_reveals import uses_library_reveal_round

        if "entry_clash" in effect:
            from .clash import begin_entry_clash

            begin_entry_clash(self, effect, continuation)
            return
        if "defender_clash" in effect:
            from .clash import begin_defender_clash

            begin_defender_clash(self, effect, continuation)
            return
        if uses_library_reveal_round(effect):
            from .apnap_library_reveals import begin_library_reveal_round

            begin_library_reveal_round(self, effect, continuation)
            return
        from ..rules.repeated_apnap_payment import is_payment_round

        if uses_opponent_land_search(effect):
            from .fixed_opponent_land_search import begin_opponent_land_search

            begin_opponent_land_search(self, effect, continuation)
            return

        if uses_all_colored_sacrifice(effect):
            from .colored_permanent_sacrifice import resolve_all_colored_permanent_sacrifice

            resolve_all_colored_permanent_sacrifice(self, effect=effect, resume=continuation)
            return

        if uses_created_token_fights(effect):
            from .created_token_fights import begin_created_token_fights

            begin_created_token_fights(self, effect, continuation)
            return

        if is_payment_round(effect):
            from .repeated_apnap_payment import begin_payment_round

            begin_payment_round(self, effect, continuation)
            return

        validate_opponent_blight_choice(self, effect, continuation)
        effect = bind_most_lands_sacrifice_players(self, effect, continuation)
        queue = self._apnap_round_players(effect, continuation)
        validate_apnap_choice_effect(self, effect, continuation)
        choice_state = {
            "queue": queue,
            "player_order": list(queue),
            "selected": {},
            "effect": dict(effect),
            "resume": dict(continuation),
        }
        if _has_hand_obligations(effect):
            self._issue_hand_obligation_cursor({**choice_state, "discard_replies": []})
            return
        cohort = _retention_cohort_field(effect)
        if cohort:
            choice_state[cohort] = self._retention_candidates(effect, queue)
        seal_fractional_counts(self, choice_state)
        self._issue_next_apnap_choice(choice_state)

    def _retention_candidates(self, effect, player_order):
        return {
            seat: {
                ref: self._resolve_object(seat, ref, zones={"battlefield"}).logical_object_id
                for ref in self._choice_options(seat, effect)
            }
            for seat in player_order
        }

    def _apnap_round_players(self, effect, continuation) -> list[str]:
        players_spec = effect.get("players", "all")
        from .apnap_contract import opponent_exile_greatest_mv_players
        opp_exile_players = opponent_exile_greatest_mv_players(self, effect, continuation)
        if opp_exile_players is not None:
            return list(opp_exile_players)
        greatest_players = greatest_power_sacrifice_players(self, effect, continuation)
        if uses_caster_discard_payment(effect):
            caster = caster_discard_player_for_choice(self, effect, continuation)
            return [caster] if caster in self.active_seats else []
        if greatest_players is not None:
            for seat in greatest_players:
                self._choice_options(seat, effect, resume=continuation)
            return list(greatest_players)
        if players_spec == "all":
            return self.apnap_order()
        if players_spec in ("opponents", OTHER_PLAYER_SACRIFICE_SCOPE):
            actor = str(effect.get("actor") or (self.state.stack[-1].controller if self.state.stack else ""))
            if actor not in self.active_seats:
                raise GameRuleError("APNAP opponent choice actor is unavailable")
            return [seat for seat in self.apnap_order() if seat != actor]
        if not players_spec:
            raise GameRuleError("APNAP choice players are malformed")
        try:
            return list(ordered_selected_players(players_spec, self.apnap_order()))
        except TargetCardinalityError as exc:
            raise GameRuleError("APNAP choice players are malformed") from exc

    def _validate_apnap_round(self, state: Mapping[str, Any]) -> list[str]:
        """A clause has one completed prefix, including seats with no options."""
        # semantic_frame.instruction_pointer and the effects tail already
        # persist the clause. Never sample options for a later clause here.
        if not isinstance(state.get("effect"), Mapping) or not isinstance(state.get("resume"), Mapping):
            raise GameRuleError("Malformed APNAP choice continuation")
        selected = state.get("selected")
        queue = state.get("queue")
        if not isinstance(selected, Mapping) or not isinstance(queue, (tuple, list)):
            raise GameRuleError("Malformed APNAP choice round")
        expected = self._apnap_round_players(state["effect"], state["resume"])
        # Reconstruct legacy order from the instruction, never JSON map order.
        order = state.get("player_order", expected)
        if (not isinstance(order, (tuple, list)) or list(order) != expected
                or set(selected) != set(expected[:len(selected)])
                or list(queue) != expected[len(selected):]):
            raise GameRuleError("APNAP choice round out of order")
        return expected

    def _advance_apnap_choice(
        self, state: dict[str, Any], seat: str, refs: Sequence[str],
    ) -> None:
        """Advance automatic and pilot selections through the same cursor."""
        queue = state["queue"]
        if not queue or queue[0] != seat or seat in state["selected"]:
            raise GameRuleError("APNAP choice cursor changed")
        state["selected"] = {**state["selected"], seat: list(refs)}
        state["queue"] = list(queue[1:])
        self._issue_next_apnap_choice(state)

    def _issue_next_apnap_choice(self, state: dict[str, Any]) -> None:
        queue = list(state["queue"])
        if not queue:
            self._apply_apnap_choices(state)
            return
        seat = queue[0]
        effect = state["effect"]
        options = self._choice_options(seat, effect, resume=state["resume"])
        count = apnap_required_count(state, seat, options)
        requires_full_count = effect.get("require_full_count") is True or DECLINED_LIFE_LOSS in effect
        if requires_full_count and count < int(effect.get("count", 1)):
            self._advance_apnap_choice(state, seat, ())
            return
        fixed_keep_set = (
            (KEEP_THREE_SACRIFICE_FIELD in effect or KEEP_COUNTER_FIELD in effect) and len(options) == count
        )
        if count == 0 or fixed_keep_set:
            self._advance_apnap_choice(state, seat, options if fixed_keep_set else ())
            return
        self.permissions.issue(
            kind="choice.apnap",
            role="pilot",
            actors=[seat],
            allowed_actions=["choose"],
            payload_by_actor={
                seat: {
                    "prompt": str(effect.get("prompt") or "Choose card(s)"),
                    "count": count,
                    "options": options,
                    **({"minimum": 0} if COUNTER_TRUCE in effect or KEEP_UP_TO_TWO_SACRIFICE_FIELD in effect
                       or sacrifice_can_decline(effect)
                       or any_number_sacrifice_count(effect.get("count")) else {}),
                    **({"order": HAND_TOP_FIRST} if is_affected_hand_top_choice(effect) else {}),
                    "prior_public_choices": {} if _private_apnap_choice(effect) else {
                        player: list(state["selected"][player])
                        for player in state["player_order"] if player in state["selected"]
                    },
                    **({DECLINED_LIFE_LOSS: effect[DECLINED_LIFE_LOSS],
                        "prior_payment_choices": {player: bool(refs) for player, refs in state["selected"].items()}}
                       if DECLINED_LIFE_LOSS in effect else {}),
                    **({'discard_options': alternative} if (alternative:=alternative_discard_options(self,effect,seat,options)) is not None else {}),
                }
            },
            continuation={
                "selection": self._apnap_selection_continuation(
                    actor=seat,
                    state=state,
                    legal_refs=tuple(options),
                ).to_dict()
            },
        )

    def _library_arrival_snapshot(self, changes, position):
        from ..library_order_model import DepartedLibraryArrivalOrder
        from ..rules.library_partition import validate_ordered_library_destination

        try:
            members = tuple(oid for oid, dest in changes)
            cards = [self.state.cards[oid] for oid in members]
            plan = DepartedLibraryArrivalOrder(cards[0].owner, position, members)
            validate_ordered_library_destination(self, self.state.cards, changes, plan)
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise GameRuleError("Invalid library arrival group") from exc
        identities = {card.ref: card.logical_object_id for card in cards}
        if len(identities) != len(cards) or not all(identities.values()):
            raise GameRuleError("Expected distinct current library arrivals")
        return plan, identities

    def _issue_library_arrivals(self, changes, *, position, reason):
        if self.state.pending_decision is not None or type(reason) is not str or not reason:
            raise GameRuleError("Library order requires an uninterrupted movement")
        plan, identities = self._library_arrival_snapshot(tuple(changes), position)
        seat = plan.chooser
        selection = SelectionContinuation(
            contract=SelectionContract.NONTARGET_CHOICE,
            operation_id="library.departure_order", actor=seat, visibility="actor_private",
            state_revision=self.state.revision,
            payload=FrozenMap({"plan": plan.to_dict(), "identities": identities, "reason": reason}),
        )
        self.permissions.issue(
            kind="choice.apnap", role="pilot", actors=[seat], allowed_actions=["choose"],
            payload_by_actor={seat: {
                "prompt": f"Order library arrivals at position {position}, "
                          + ("bottom first" if position == "bottom" else "top first"),
                "count": len(identities), "options": list(identities), "order": HAND_TOP_FIRST,
                "prior_public_choices": {},
            }},
            continuation={"selection": selection.to_dict()},
        )

    def _complete_library_arrivals(self, decision):
        from dataclasses import replace
        from ..library_order_model import DepartedLibraryArrivalOrder, LibraryArrivalOrder
        from ..zone_transitions import ZoneTransitionOwner

        try:
            selection = decode_selection_continuation(
                decision.continuation, expected_contract=SelectionContract.NONTARGET_CHOICE,
                expected_operation_id="library.departure_order",
            )
            payload = thaw_value(selection.payload)
            plan = LibraryArrivalOrder.from_dict(payload["plan"])
        except (SelectionModelError, TypeError, ValueError, KeyError) as exc:
            raise GameRuleError("Invalid private departure order") from exc
        if (type(plan) is not DepartedLibraryArrivalOrder or selection.actor != plan.chooser
                or tuple(decision.actors) != (plan.chooser,) or selection.visibility != "actor_private"
                or selection.state_revision != decision.created_revision
                or type(payload.get("reason")) is not str or not payload["reason"]):
            raise GameRuleError("Library order authority changed")
        changes = tuple((oid, "library") for oid in plan.members)
        current, identities = self._library_arrival_snapshot(changes, plan.position)
        response = decision.responses[plan.chooser]
        refs = response.get("cards", response.get("choices"))
        if (current != plan or identities != payload.get("identities")
                or not isinstance(refs, (list, tuple)) or len(refs) != len(identities)
                or any(type(ref) is not str for ref in refs) or set(refs) != set(identities)):
            raise GameRuleError("Expected an exact current library permutation")
        members = {self.state.cards[oid].ref: oid for oid in plan.members}
        ordered = replace(plan, members=tuple(members[ref] for ref in refs))
        # Preserve original publication order regardless of the private permutation.
        ZoneTransitionOwner(self).move_cards_simultaneously(
            changes, reason=payload["reason"], library_order=ordered,
        )

    def _complete_delegated_apnap_choice(self, decision: Any, operation_id: str | None) -> bool:
        from .apnap_library_reveals import OPERATION as library_reveal_operation, complete_library_reveal_choice
        from .repeated_apnap_payment import OPERATION as repeated_payment_operation, complete_payment_round_choice

        if operation_id == "library.departure_order":
            self._complete_library_arrivals(decision)
            return True
        from .clash import CLASH_OPERATIONS, complete_clash_placement
        if operation_id in CLASH_OPERATIONS:
            complete_clash_placement(self, decision, operation_id)
            return True
        if operation_id == library_reveal_operation:
            complete_library_reveal_choice(self, decision)
            return True
        if operation_id == repeated_payment_operation:
            complete_payment_round_choice(self, decision)
            return True
        from .fixed_opponent_land_search import OFFER_OPERATION, complete_opponent_land_search_offer

        if operation_id == OFFER_OPERATION:
            complete_opponent_land_search_offer(self, decision)
            return True
        from .created_token_fights import OPERATION, complete_created_token_fights

        if operation_id == OPERATION:
            complete_created_token_fights(self, decision)
            return True
        if operation_id == APNAP_RELATIVE_ORDER_OPERATION_ID:
            self._complete_relative_order_choice(decision)
            return True
        return False

    def _complete_apnap_choice(self, decision: Any) -> None:
        seat = decision.actors[0]
        raw_continuation = decision.continuation
        operation_id = (raw_continuation.get("selection") or {}).get("operation_id")
        if self._complete_delegated_apnap_choice(decision, operation_id):
            return
        legacy_state = dict(raw_continuation.get("choice_state") or {})
        legacy = _legacy_apnap_continuation(self, seat, decision, legacy_state)
        try:
            selection = decode_selection_continuation(
                raw_continuation,
                expected_contract=SelectionContract.NONTARGET_CHOICE,
                expected_operation_id=APNAP_OPERATION_ID,
                legacy=legacy,
            )
        except SelectionModelError as exc:
            raise GameRuleError(str(exc)) from exc
        if selection.actor != seat:
            raise GameRuleError("APNAP choice actor changed")
        if selection.state_revision != decision.created_revision:
            raise GameRuleError("APNAP choice state revision changed")
        payload = thaw_value(selection.payload)
        state = dict(payload.get("choice_state") or {})
        effect = dict(state.get("effect") or {})
        expected_visibility = (
            "actor_private" if _private_apnap_choice(effect) else "public"
        )
        if selection.visibility != expected_visibility:
            raise GameRuleError("APNAP choice visibility changed")
        if not _has_hand_obligations(effect):
            state["player_order"] = self._validate_apnap_round(state)
            queue = list(state["queue"])
            if not queue or queue[0] != seat:
                raise GameRuleError("APNAP choice queue actor changed")
        resume = dict(state.get("resume") or {})
        hand_top = is_affected_hand_top_choice(effect)
        blight = validate_opponent_blight_choice(self, effect, resume) is not None
        seal_sacrifice = effect.get("players") == OTHER_PLAYER_SACRIFICE_SCOPE or any(key in effect for key in (
            GREATEST_POWER_SACRIFICE_FIELD, CONTROLLER_SACRIFICE_LIFE_FIELD,
            ENTRY_SACRIFICE_POWER_DRAW_FIELD, ENTRY_SACRIFICE_POWER_TREASURE_FIELD, ATTACK_SACRIFICE_STAT_FIELD,
            TARGET_SACRIFICE_TOUGHNESS_FIELD, COUNTED_SACRIFICE_TOKEN_FIELD, ANY_NUMBER_SACRIFICE_FIELD,
            SHARED_TYPE_SACRIFICE,
            ORDER_GRAVEYARD_ARRIVALS,
            "opponent_exile_greatest_mv",
        ))
        if (is_typed_hand_exile(effect) or hand_top or DECLINED_LIFE_LOSS in effect or seal_sacrifice
                or _retention_cohort_field(effect) is not None
                or COUNTER_TRUCE in effect
                or 'scheduled_permanent_return_offered' in resume):
            validate_apnap_choice_effect(self, effect, resume)
        if str(resume.get("stack_ref") or "") != str(
            selection.stack_ref or ""
        ):
            raise GameRuleError("APNAP choice stack identity changed")
        if "selection" in raw_continuation and selection.stack_ref:
            item = next(
                (
                    candidate
                    for candidate in self.state.stack
                    if candidate.ref == selection.stack_ref
                ),
                None,
            )
            if item is None:
                raise GameRuleError(
                    "The APNAP choice's stack object no longer exists"
                )
            if selection.source_ref != self._stack_source_ref(item):
                raise GameRuleError("APNAP choice source identity changed")
        response = decision.responses[seat]
        raw_values = response.get("cards") or response.get("choices") or []
        if not isinstance(raw_values, (tuple, list)):
            raise GameRuleError("APNAP choices require a list of references")
        values = list(raw_values)
        if _has_hand_obligations(effect):
            _, _, cursor = self._hand_obligation_cursor(state)
            if (cursor is None or seat != cursor[0] or len(values) != 1
                    or type(values[0]) is not str or values[0] not in cursor[2]
                    or cursor[2] != payload.get("legal_refs")
                    or payload.get("private_incarnations") != self._discard_bindings(state)):
                raise GameRuleError("Invalid or stale simultaneous hand choice")
            state["discard_replies"].extend(values)
            self._issue_hand_obligation_cursor(state)
            return
        options = self._choice_options(seat, effect, resume=state["resume"])
        issued_options = tuple(str(value) for value in payload.get("legal_refs", ()))
        if "selection" in raw_continuation and tuple(options) != issued_options:
            raise GameRuleError("APNAP choice candidates changed")
        snapshot = self._apnap_private_snapshot(state, seat, options)
        if snapshot and payload.get("private_incarnations") != snapshot:
            raise GameRuleError("Private APNAP choices changed or lack an identity snapshot")
        if snapshot and any(type(value) is not str or value not in options for value in values):
            # Avoid the general resolver's ambiguous-name diagnostic. It can
            # enumerate matching cards in another player's hidden zone.
            raise GameRuleError("Expected an issued private APNAP reference")
        required = apnap_required_count(state, seat, options)
        up_to_two = KEEP_UP_TO_TWO_SACRIFICE_FIELD in effect
        arbitrary = up_to_two or any_number_sacrifice_count(effect.get("count"))
        if DECLINED_LIFE_LOSS in effect:
            allowed_counts = object_payment_cardinalities(effect["count"])
        else:
            allowed_counts = (0, required) if COUNTER_TRUCE in effect or sacrifice_can_decline(effect) else (required,)

        def count_is_allowed(count):
            return count <= required if arbitrary else count in allowed_counts

        count_error = f"{seat} must choose {'up to' if up_to_two else 'exactly'} {required} option(s)"
        if not alternative_discard_count(effect.get('count')) and not count_is_allowed(len(values)):
            raise GameRuleError(count_error)
        refs: list[str] = []
        selected_incarnations = {}
        for value in values:
            card = self._resolve_object(
                seat,
                str(value),
                zones={str(effect.get("zone") or "battlefield")},
            )
            if card.ref not in options or card.ref in refs:
                raise GameRuleError("Invalid or duplicate APNAP choice")
            refs.append(card.ref)
            if (hand_top
                    or seal_sacrifice
                    or COUNTER_TRUCE in effect
                    or blight):
                selected_incarnations[card.ref] = card.logical_object_id
        if (not validate_alternative_discard_choice(self,effect,seat,options,refs,response.get('discard_mode'))
                and not count_is_allowed(len(refs))):
            raise GameRuleError(count_error)
        if hand_top or seal_sacrifice or COUNTER_TRUCE in effect:
            identity_field = ("hand_top_incarnations" if hand_top else
                              COUNTER_TRUCE_INCARNATIONS if COUNTER_TRUCE in effect else GREATEST_POWER_SACRIFICE_INCARNATIONS)
            state[identity_field] = {**state.get(identity_field, {}), **selected_incarnations}
        if blight:
            state[OPPONENT_BLIGHT_INCARNATIONS] = {**state.get(OPPONENT_BLIGHT_INCARNATIONS, {}), **selected_incarnations}
        self._advance_apnap_choice(state, seat, refs)

    def _declined_object_payments(self, state, player_order, actor):
        effect = state['effect']
        if uses_caster_discard_payment(effect):
            caster = caster_discard_player_for_choice(self, effect, state["resume"])
            expected = [caster] if caster in self.active_seats else []
        else:
            expected = [seat for seat in self.apnap_order() if effect['players'] == 'all' or seat != actor]
        if player_order != expected or set(state['selected']) != set(expected):
            raise GameRuleError('APNAP optional payment seats changed')
        declining = []
        for seat in expected:
            refs = state['selected'][seat]
            if not isinstance(refs, (list, tuple)) or len(refs) not in object_payment_cardinalities(effect["count"]):
                raise GameRuleError("APNAP optional payment requires the full payment or a decline")
            if not refs:
                declining.append(seat)
                continue
            eligible = self._choice_options(seat, effect, resume=state["resume"])
            if any(ref not in eligible for ref in refs):
                raise GameRuleError('An APNAP payment object is no longer eligible')
        return declining

    def _sacrifice_discard_followup(self, state, player_order, actor):
        from ..rules.sacrifice_discard_fallback import sacrifice_discard_fallback_effects, uses_sacrifice_discard_fallback

        effect = state["effect"]
        if not uses_sacrifice_discard_fallback(effect):
            return ()
        validate_apnap_choice_effect(self, effect, state["resume"])
        try:
            return sacrifice_discard_fallback_effects(
                actor=actor, player_order=player_order, selected=state["selected"], active_seats=self.active_seats,
            )
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc

    def _resolve_apnap_retention(self, state, effect, player_order, selected_refs):
        """Revalidate retained objects before committing the complementary sacrifice set."""
        counter_keep = KEEP_COUNTER_FIELD in effect
        cohort = _retention_cohort_field(effect)
        up_to_two = cohort == KEEP_UP_TO_TWO_OFFERED_FIELD
        kept_refs = tuple(selected_refs)
        if cohort:
            validate_apnap_choice_effect(self, effect, state["resume"])
            expected_order = effect["players"] if up_to_two else self.apnap_order()
            if player_order != expected_order:
                raise GameRuleError("Retention choices lost their current APNAP player order")
            try:
                selected_refs = list(unkept_permanents_in_apnap_order(
                    player_order, state.get(cohort), state["selected"],
                    self._retention_candidates(effect, player_order),
                    quota=2 if up_to_two else 1 if counter_keep else 3, allow_fewer=up_to_two,
                ))
            except (TypeError, ValueError, KeyError) as exc:
                raise GameRuleError(str(exc)) from exc
        if counter_keep:
            from ..sacrifice_prohibition_model import sacrifice_is_prohibited

            selected_refs = [ref for ref in selected_refs if not sacrifice_is_prohibited(
                self.state, self._resolve_object(effect["actor"], ref, zones={"battlefield"}),
            )]
        return counter_keep, cohort, kept_refs, selected_refs

    def _apply_apnap_choices(self, state: dict[str, Any]) -> None:
        from ..rules.combat_damage_linked_exile_play import prepend_linked_play_after_exile
        state = prepend_linked_play_after_exile(state)
        if "scheduled_draw_result" in state["resume"]:
            from ..drawing.scheduled_draw_coordination import complete_scheduled_apnap_result

            complete_scheduled_apnap_result(self, state)
            return
        effect = state["effect"]
        if COUNTER_TRUCE in effect:
            _resume_counter_truce(self, state)
            return
        if blight_item := validate_opponent_blight_choice(self, effect, state["resume"]):
            apply_opponent_blight_choices(self, state, blight_item)
            return
        then = str(effect.get("then") or "sacrifice")
        hand_top = is_affected_hand_top_choice(effect)
        selected_refs: list[str] = []
        player_order = list(
            state.get("player_order") or state["selected"].keys()
        )
        if hand_top:
            revalidate_ordered_hand_choices(self, state, player_order)
        revalidate_sacrifice_incarnations(self, state, player_order)
        for seat in player_order:
            refs = state["selected"].get(seat, ())
            # The zone owner appends arrivals. Reverse each owner's top-first choice.
            for ref in reversed(refs) if hand_top else refs:
                if ref in selected_refs:
                    raise GameRuleError("APNAP choices contain a duplicate object")
                selected_refs.append(ref)
        counter_keep, cohort, kept_refs, selected_refs = self._resolve_apnap_retention(
            state, effect, player_order, selected_refs,
        )
        destination = {
            "sacrifice": "graveyard",
            "discard": "graveyard",
            "exile": "exile",
            "return_owner_hand": "hand",
            HAND_TOP_APNAP_RESULT: "library",
        }.get(then)
        if destination is None:
            raise GameRuleError(f"Unsupported APNAP continuation {then}")
        resume = state["resume"]
        stack_ref = str(resume.get("stack_ref") or "")
        item = next(
            (
                candidate
                for candidate in self.state.stack
                if candidate.ref == stack_ref
            ),
            None,
        )
        actor = str(effect.get("actor") or "") or (
            item.controller if item is not None else ""
        )
        if not actor:
            raise GameRuleError("APNAP choice commit has no controller")
        declining = []
        if DECLINED_LIFE_LOSS in effect:
            validate_apnap_choice_effect(self, effect, resume)
            declining = self._declined_object_payments(state, player_order, actor)
        order_arrivals = effect.get(ORDER_GRAVEYARD_ARRIVALS) is True or (
            SHARED_TYPE_SACRIFICE in effect and effect["players"] == "opponents"
        )
        semantic_frame = dict(resume.get("semantic_frame") or {})
        instruction_pointer = int(
            semantic_frame.get("instruction_pointer", 0)
        )
        full_count_required = effect.get("require_full_count") is True
        full_count_paid = not full_count_required or len(selected_refs) == int(effect.get("count", 1))
        if uses_caster_discard_payment(effect) and not player_order:
            commit_effects = []
        elif LINKED_FADING_HAND_BINDING in effect:
            validate_apnap_choice_effect(self, effect, resume)
            commit_effects = [{
                "op": LINKED_EXILE_RETURN_OPERATION, "phase": "exile", "cards": selected_refs,
                "binding_id": effect[LINKED_FADING_HAND_BINDING],
                "spec": LinkedExileReturnSpec(
                    timing=LINKED_ABILITY_TIMING,
                    schema_version=LINKED_FADING_EXILE_VERSION,
                    fading_scope=LinkedFadingScope.OPPONENT_HAND,
                ).to_dict(),
            }]
        elif full_count_required and not full_count_paid:
            commit_effects = [
                dict(value) for value in effect.get("fallback_effects", [])
            ]
        else:
            commit_effects = [
                {
                    "op": APNAP_OBJECT_COMMIT_OPERATION,
                    "actor": actor,
                    "object_refs": selected_refs,
                    "expected_zones": [
                        str(effect.get("zone") or "battlefield")
                    ],
                    "destination": destination,
                    "reason": (
                        f"simultaneous APNAP {then}"
                        if then != "exile"
                        else "simultaneous APNAP choice"
                    ),
                    "event_code": f"choice.{then}",
                    "message": f"Applied simultaneous {then} choices.",
                    **({ORDER_GRAVEYARD_ARRIVALS: True} if order_arrivals else {}),
                    **sacrifice_life_commit_fields(effect, state, actor=actor, selected_refs=selected_refs),
                    **ordered_opponent_sacrifice_commit_fields(self, item, effect),
                    **counted_sacrifice_token_commit_fields(
                        effect, state, actor=actor, selected_refs=selected_refs,
                        incarnation_field=GREATEST_POWER_SACRIFICE_INCARNATIONS,
                    ),
                    **any_number_sacrifice_commit_fields(
                        self, item, effect, state, actor=actor, selected_refs=selected_refs,
                        incarnation_field=GREATEST_POWER_SACRIFICE_INCARNATIONS,
                    ),
                    **({ORDER_GRAVEYARD_ARRIVALS: True} if counter_keep else {}),
                    **({SELECTED_DISCARD_DRAW_FIELD: 1} if SELECTED_DISCARD_DRAW_FIELD in effect else {}),
                    **({DECLINED_LIFE_LOSS: effect[DECLINED_LIFE_LOSS], 'declining_players': declining}
                       if declining else {}),
                }
            ]
        placement, restriction = (), ()
        if counter_keep:
            identities = {ref: identity for rows in state[cohort].values() for ref, identity in rows.items()}
            placement, restriction = keep_counter_followups(
                kept_refs, identities, actor=actor, source=self._stack_source_ref(item) or item.ref,
            )
        self._continue_resolution(
            stack_ref=stack_ref,
            effects=[
                *placement,
                *commit_effects,
                *restriction,
                *self._sacrifice_discard_followup(state, player_order, actor),
                *shared_sacrifice_followup(self, effect, actor=actor, selected=selected_refs, declining=declining),
                *selected_discard_draw_followup(self, item, effect, selected_refs, player_order),
                *zero_land_sacrifice_search(self, item, effect, selected_refs),
                *zero_sacrifice_search_effects(self, effect, actor, selected_refs),
                *(dict(item) for item in resume.get("effects", [])),
            ],
            destination=resume.get("destination"),
            note=str(resume.get("note") or ""),
            instruction_pointer=instruction_pointer,
        )

    def _issue_multi_clause_apnap(
        self,
        *,
        clauses: Sequence[ApnapClauseSpec | Mapping[str, Any]],
        continuation: Mapping[str, Any],
    ) -> None:
        """Issue a multi-sentence CR 608.2e APNAP sequence through the live engine.

        Clause 1 collects choices in APNAP order and applies simultaneously via
        ``commit_apnap_object_choices``; once its mutations are committed and
        visible (no mid-resolution SBAs per CR 704.3), ``_continue_resolution``
        advances to clause 2, which freshly queries ``apnap_order()`` and
        ``_choice_options()`` against the stabilized post-clause-1 state.
        """
        plan = MultiClauseApnapPlan.from_clauses(clauses)
        for clause in plan.clauses:
            if clause.effect.get("op") != "choose_cards_apnap":
                raise GameRuleError(
                    f"Live multi-clause APNAP clause {clause.clause_id!r} requires op 'choose_cards_apnap'"
                )
        all_effects = plan.to_effects()
        first_effect = all_effects[0]
        tail_effects = all_effects[1:]
        existing_tail = [dict(e) for e in continuation.get("effects", ())]
        next_continuation = {
            **dict(continuation),
            "effects": [*tail_effects, *existing_tail],
            "multi_clause_apnap": {
                "clause_ids": [c.clause_id for c in plan.clauses],
                "total": len(plan.clauses),
            },
        }
        self._issue_apnap_choice(effect=first_effect, continuation=next_continuation)

    def _issue_relative_order_choice(
        self,
        *,
        resolving_controller: str,
        subjects: Sequence[AffectedActionSubject],
        continuation: Mapping[str, Any],
        chosen_orders: Mapping[str, Sequence[str]] | None = None,
        prompt: str | None = None,
    ) -> tuple[AffectedActionSubject, ...] | None:
        """Issue a CR 608.2f relative-order choice to the resolving controller.

        Returns ``None`` when paused awaiting the resolving controller's ordering
        of an affected player's multiple subjects, or the complete ordered tuple
        once every multi-subject bucket has an exact permutation.
        """
        if resolving_controller not in self.active_seats:
            raise GameRuleError("Resolving controller for relative order is not active")
        apnap = self.apnap_order()
        pending_groups = pending_relative_order_groups(subjects, apnap)
        orders = {seat: list(refs) for seat, refs in (chosen_orders or {}).items()}
        next_group = next(
            ((seat, group) for seat, group in pending_groups if seat not in orders),
            None,
        )
        if next_group is None:
            return resolve_relative_action_order(
                subjects, apnap_order=apnap, controller_orders=orders,
            )
        affected_seat, bucket = next_group
        options = [item.ref for item in bucket]
        resume = dict(continuation)
        stack_ref = str(resume.get("stack_ref") or "") or None
        stack_item = next(
            (candidate for candidate in self.state.stack if candidate.ref == stack_ref),
            None,
        )
        source_ref = self._stack_source_ref(stack_item) if stack_item is not None else None
        selection = SelectionContinuation(
            contract=SelectionContract.NONTARGET_CHOICE,
            operation_id=APNAP_RELATIVE_ORDER_OPERATION_ID,
            actor=resolving_controller,
            state_revision=self.state.revision,
            stack_ref=stack_ref,
            source_ref=source_ref,
            visibility="public",
            payload=FrozenMap(
                {
                    "resolving_controller": resolving_controller,
                    "affected_player": affected_seat,
                    "bucket_refs": tuple(options),
                    "subjects": tuple(item.to_dict() for item in subjects),
                    "chosen_orders": orders,
                    "apnap_order": tuple(apnap),
                    "resume": resume,
                }
            ),
        )
        self.permissions.issue(
            kind="choice.apnap",
            role="pilot",
            actors=[resolving_controller],
            allowed_actions=["choose"],
            payload_by_actor={
                resolving_controller: {
                    "prompt": prompt
                    or f"Order {affected_seat}'s affected subjects (first to last)",
                    "count": len(options),
                    "options": options,
                    "order": "first_to_last",
                    "affected_player": affected_seat,
                    "prior_public_choices": dict(orders),
                }
            },
            continuation={"selection": selection.to_dict()},
        )
        return None

    def _complete_relative_order_choice(
        self,
        decision: Any,
    ) -> tuple[AffectedActionSubject, ...] | None:
        """Validate and advance a CR 608.2f resolving-controller relative-order reply."""
        seat = decision.actors[0]
        try:
            selection = decode_selection_continuation(
                decision.continuation,
                expected_contract=SelectionContract.NONTARGET_CHOICE,
                expected_operation_id=APNAP_RELATIVE_ORDER_OPERATION_ID,
            )
        except SelectionModelError as exc:
            raise GameRuleError(str(exc)) from exc
        if selection.actor != seat or tuple(decision.actors) != (seat,):
            raise GameRuleError("Relative order choice actor changed")
        if selection.state_revision != decision.created_revision:
            raise GameRuleError("Relative order choice state revision changed")
        if selection.visibility != "public":
            raise GameRuleError("Relative order choice visibility changed")
        payload = thaw_value(selection.payload)
        resolving_controller = payload.get("resolving_controller")
        affected_player = payload.get("affected_player")
        if resolving_controller != seat or resolving_controller not in self.active_seats:
            raise GameRuleError("Only the resolving controller may choose relative order")
        if selection.stack_ref:
            item = next(
                (candidate for candidate in self.state.stack if candidate.ref == selection.stack_ref),
                None,
            )
            if item is None:
                raise GameRuleError("The relative-order choice's stack object no longer exists")
            if selection.source_ref != self._stack_source_ref(item):
                raise GameRuleError("Relative order choice source identity changed")
        bucket_refs = tuple(payload.get("bucket_refs") or ())
        if tuple(self.apnap_order()) != tuple(payload.get("apnap_order") or ()):
            raise GameRuleError("APNAP order changed before relative order completed")
        response = decision.responses[seat]
        submitted = response.get("order")
        if submitted is None:
            submitted = response.get("cards")
        if submitted is None:
            submitted = response.get("choices")
        if (
            not isinstance(submitted, (tuple, list))
            or len(submitted) != len(bucket_refs)
            or any(type(ref) is not str for ref in submitted)
            or set(submitted) != set(bucket_refs)
        ):
            raise GameRuleError("Relative order must be an exact permutation of the affected subjects")
        subjects = tuple(
            AffectedActionSubject.from_dict(row) for row in payload.get("subjects") or ()
        )
        chosen_orders = dict(payload.get("chosen_orders") or {})
        chosen_orders[affected_player] = list(submitted)
        resume = dict(payload.get("resume") or {})
        resolved = self._issue_relative_order_choice(
            resolving_controller=resolving_controller,
            subjects=subjects,
            continuation=resume,
            chosen_orders=chosen_orders,
        )
        if resolved is not None and resume.get("stack_ref"):
            stack_ref = str(resume["stack_ref"])
            target_item = next(
                (candidate for candidate in self.state.stack if candidate.ref == stack_ref),
                None,
            )
            if target_item is not None:
                target_item.context[RESOLVED_RELATIVE_ORDER_CONTEXT] = [
                    entry.to_dict() for entry in resolved
                ]
            if resume.get("effects"):
                semantic_frame = dict(resume.get("semantic_frame") or {})
                self._continue_resolution(
                    stack_ref=stack_ref,
                    effects=[dict(eff) for eff in resume["effects"]],
                    destination=resume.get("destination"),
                    note=str(resume.get("note") or ""),
                    instruction_pointer=int(semantic_frame.get("instruction_pointer", 0)),
                )
        return resolved


def _legacy_apnap_continuation(owner, seat, decision, legacy_state):
    return SelectionContinuation(
        contract=SelectionContract.NONTARGET_CHOICE,
        operation_id=APNAP_OPERATION_ID,
        actor=seat,
        state_revision=decision.created_revision,
        stack_ref=str(
            dict(legacy_state.get("resume") or {}).get("stack_ref") or ""
        )
        or None,
        visibility=(
            "actor_private"
            if _private_apnap_choice(dict(legacy_state.get("effect") or {}))
            else "public"
        ),
        payload=FrozenMap(
            {
                "choice_state": legacy_state,
                "legal_refs": owner._choice_options(
                    seat, dict(legacy_state.get("effect") or {}), resume=legacy_state.get("resume"),
                )
                if legacy_state
                else (),
            }
        ),
    )


def _resume_counter_truce(owner, state):
    from ..rules.apnap_counter_attack_truce import counter_attack_truce_commit_effect

    resume = state["resume"]
    owner._continue_resolution(
        stack_ref=resume["stack_ref"],
        effects=[counter_attack_truce_commit_effect(owner, state), *resume["effects"]],
        destination=resume.get("destination"),
        note=str(resume.get("note") or ""),
        instruction_pointer=resume["semantic_frame"]["instruction_pointer"],
    )
