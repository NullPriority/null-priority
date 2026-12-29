from __future__ import annotations

from ...cast_timing import ActionWindow
from ..temporary_cast_timing import consume_temporary_play_timing
from ...spell_mana_counts import capture_spell_mana_counts, treasure_mana_spent
from ...cast_origin_replacement import MAIN_PHASE_CAST_CONTEXT, MainPhaseCastFact, needs_own_main_phase_cast_fact
from .spell_context import (
    PAID_SACRIFICE_FACT_FIELDS, declared_spell_context,
)
from .zone_cost_commit import (
    commit_card_cost_changes, commit_granted_escape_zone_costs, commit_ordered_zone_costs,
    _resolve_fixed_zone_change_additional_cost,
)
from .whole_zone_costs import commit_whole_zone_costs
from .colored_hand_credit import commit_hand_credit_payment, hand_credit_reserved_ids, selected_hand_credit_objects
from ...impending_model import impending_payment_context
from ..paid_alternative_cast_facts import paid_alternative_cast_context
from ...scalar_effect_amount_model import (
    PAID_SACRIFICE_STAT_CAPABILITY,
    PaidCreatureStatSnapshot,
    PaidSacrificeManaValueSnapshot,
)
from ...paid_sacrifice_conditions import PaidSacrificeCharacteristics
from ...adventure import adventure_stack_context
from ...omen import omen_stack_context
from ..optional_life_cost_model import optional_life_cost_amount
from ...printed_mana_cost_model import printed_phyrexian_life_payment
from .turn_cast_grants import (
    underlying_cast_cost_option_id, commit_turn_cast_grant_use,
    retrace_discard_sacrifice_schema, revalidate_retrace_grant_use,
)

from ..reveal_additional_cost import REVEAL_ADDITIONAL_COST_KIND
from ..behold_additional_cost import BEHOLD_ADDITIONAL_COST_KIND, BEHOLD_COST_INFORMATION_FIELD
from .reveal_costs import commit_reveal_additional_costs
from ...trigger_discovery import _ordered_event_sources

from contextlib import contextmanager
from contextvars import ContextVar
import copy
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from ...cost_payments import ManaCostPayment
    from ..mana_pool_payment import ManaPoolAllocation

from ...additional_cost_vocabulary import ZONE_CHANGE_COST_KIND
from ...cascade import cascade_trigger_items
from ...casting_payment_keywords import CastingPaymentKeywordError
from ...compiled_cast_costs import compiled_evoke_specs
from ...storm import prior_storm_spell_count, sacrifice_cast_copy_trigger_items, storm_trigger_items
from ...replicate import replicate_trigger_items
from ...conspire import conspire_trigger_items
from ...convoke import ConvokeError
from ...counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    commit_prepared_counter_placements,
    prepare_counter_placements,
)
from ...compiled_morph import compiled_fixed_mana_face_down_method_spec
from ...compiled_madness import current_fixed_cast_lifecycle_spec
from ...compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec, compiled_mayhem_permission
from ...printed_mana_cost_model import cast_snow_payment_kwargs
from .face_queries import TYPED_MANA_SPEND_TYPE_LINE_FIELD, prospective_cast_card
from ...cast_lifecycles import (
    FixedCastLifecycleError,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    fixed_cast_lifecycle_stack_fields,
)
from ...compiled_kicker import validate_kicker_commit
from .paid_entry_copy_costs import (
    commit_paid_entry_copy_exile,
    paid_entry_copy_cast_context,
    validate_paid_entry_copy_commit,
)
from .multikicker_costs import multikicker_cast_context, validate_multikicker_commit
from .replicate_costs import replicate_cast_context, validate_replicate_commit
from .conspire_costs import conspire_cast_context, conspire_tap_cards
from .flashback_grants import is_flashback_cast_option, legal_flashback_result, validate_flashback_commit
from ...evoke import EVOKE_PAYMENT_FIELD, validate_evoke_payment_marker
from ...kicker import KICKER_ANNOTATION, KICKER_MECHANIC_ID
from ...life_state import LifeStateError, pay_life_cost
from ...model import StackItem, YieldPolicy
from ...drawing.coordinator import (
    PendingProcessDrawHold,
    can_pay_characteristic_cost_with_held_draw,
    characteristics_for_held_draw,
    hold_draw_during_process,
    project_held_draw_for_viewer,
    resolve_held_draws_for_process,
)
from ...drawing.miracle_model import MIRACLE_TRIGGER_EVENT
from ...morph import (
    FACE_DOWN_CAST_METHODS,
    FixedManaMorphSpec,
    MORPH_FACE_DOWN_LABEL,
    MORPH_CAST_METHOD,
    MorphError,
    VariableXFaceDownMethodSpec,
)
from ...cast_event_type_model import (
    CAST_EVENT_TYPE_SNAPSHOT_VERSION_FIELD,
    cast_event_type_line,
    physical_card_event_context,
)
from ..spell_cast_events import SpellCastEvent, _colors, cast_creature_target_controllers
from ...selection.exile_cast import mana_value_of_cost
from ...zone_object_state import (
    mark_card_face_down_for_morph,
    mark_card_fixed_cast_lifecycle,
    mark_card_flashed_back,
    mark_card_kicked,
)
from ...stack_counter import oracle_has_intrinsic_counter_prohibition
from ...tap_state import dispatch_tapped_cost_group, set_permanent_tapped
from ...trigger_processing import collect_trigger_items, enqueue_trigger_batch
from ..target_announcements import (
    collect_legacy_paid_ward_occurrences, dispatch_legacy_paid_target_announcements,
)
from ...errors import StateInvariantError
from ...mana_spend_rules import consume_paid_mana_protection
from .source_placement import (
    AnnouncedCastGrants, commit_cast_permissions, commit_graveyard_cast_grants,
    observe_cast_source_placement, reserve_exile_play,
)
from .graveyard_departure import capture_graveyard_cast_departure, collect_graveyard_cast_departure
from ...zone_trigger_events import ZoneTransitionKind
from ..action_proposals import CastProposal, thaw_json
from ..casting_additional_costs import (
    AdditionalCostError, announced_cost_x,
    fixed_counter_additional_cost,
    fixed_counter_cost_candidates,
)
from ..casting_additional_cost_groups import (
    fixed_life_payment_additional_cost, announced_x_life_additional_cost,
)
from .blight_costs import (
    BlightCastPayment, blight_cast_mana_response, blight_cast_replacement_scope, prepare_blight_cast_payment,
)
from .model import CastProposalError
from .costs import _validate_random_leaf, revalidate_convoke_payment, revalidate_delve_payment


class CastCommitHost(Protocol):
    state: Any
    semantics: Any
    seats: list[str]

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str],
        controlled_only: bool = False,
        owned_only: bool = False,
    ) -> Any: ...

    def card_record(self, card: Any) -> Any: ...

    def _pay_for_cost(
        self,
        seat: str,
        requirements: Mapping[str, int],
        response: Mapping[str, Any],
        *,
        exclude_sources: set[str] | None = None,
        spend_context: Any = None,
        snow_required: int = 0,
        unavailable_for_reply: frozenset[str] = frozenset(),
    ) -> ManaCostPayment: ...

    def _spell_mana_spend_context(self, type_line: str) -> Any: ...

    def _log(self, actor: str | None, code: str, summary: str, details: Any = None, **kwargs: Any) -> None: ...

    def move_card(self, object_id: str, zone: str, **kwargs: Any) -> Any: ...

    def _semantic_event_sources(self) -> list[Any]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _remove_from_zone(self, card: Any) -> None: ...

    def _reset_zone_change(self, card: Any, zone: str) -> None: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def _current_turn_history(self, kind: str) -> Sequence[Any]: ...

    def _stack_target_schema(self, item: Any, program: Any) -> Any: ...

    def _dispatch_zone_change_events(self, *args: Any, **kwargs: Any) -> None: ...

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]: ...

    def _record_turn_history(self, kind: str, **kwargs: Any) -> None: ...

    def _dispatch_semantic_event(self, event: str, context: Mapping[str, Any], **kwargs: Any) -> None: ...

    def _stabilize(self) -> bool: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


@dataclass(slots=True)
class _AdditionalCostCommit:
    deferred_events: list[
        tuple[
            Any,
            str,
            str,
            str,
            dict[str, Any],
            list[str],
            str,
            ZoneTransitionKind,
        ]
    ]
    source_snapshots: list[Any]
    source_zones: dict[str, str]
    source_characteristics: dict[str, dict[str, Any]]
    paid_refs: list[str]
    paid_contexts: list[dict[str, Any]]
    paid_creature_stats: PaidCreatureStatSnapshot | None = None
    paid_exile_creature_stats: PaidCreatureStatSnapshot | None = None
    pre_recorded_zone_history_ids: set[str] = field(default_factory=set)
    paid_sacrifice_mana_value: PaidSacrificeManaValueSnapshot | None = None
    paid_sacrifice_characteristics: PaidSacrificeCharacteristics | None = None
    paid_discard_reveals: set[str] = field(default_factory=set)
    beheld_linked_exile: tuple[str, Any] | None = None
    delve_linked_exile: list[Any] = field(default_factory=list)
    deferred_event_arrivals: dict[tuple[str, str], tuple[str, int, str, dict[str, int]]] = field(default_factory=dict)


def _commit_tap_costs(
    host: CastCommitHost, proposal: CastProposal, card: Any
) -> list[Any]:
    result = []
    for ref in proposal.tap_cost_refs:
        tapped = host._resolve_object(
            proposal.seat,
            ref,
            zones={"battlefield"},
            controlled_only=True,
        )
        if tapped.tapped:
            raise CastProposalError(
                f"{tapped.ref} is no longer available for a tap cost",
                status="unpayable",
                reason="tap_cost_unpayable",
            )
        set_permanent_tapped(
            host,
            tapped.ref,
            actor=proposal.seat,
            tapped=True,
            reason=f"{card.printed_name} casting cost",
            log=False,
            semantic_events=False,
        )
        host._log(
            proposal.seat,
            "cost.tap",
            f"{proposal.seat} tapped {tapped.ref} to help cast {card.printed_name}.",
            {
                "spell": card.ref,
                "object": tapped.ref,
                "cost_option": proposal.cost_option_id,
            },
            importance=1,
            changed_objects=[tapped.object_id],
            changed_players=[proposal.seat],
        )
        result.append(tapped)
    dispatch_tapped_cost_group(host, result, reason=f"{card.printed_name} casting cost")
    return result


def _pay_life_additional_cost(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
    card: Any,
    selected_option: Mapping[str, Any],
) -> None:
    amount = int(response.get("x", 0))
    from ..cast_activation_life_prohibition import cast_activate_life_payment_prohibited

    if amount and cast_activate_life_payment_prohibited(host, proposal.seat):
        raise CastProposalError(
            "Players can't pay life to cast spells",
            status="unpayable",
            reason="life_payment_prohibited",
        )
    try:
        pay_life_cost(host, proposal.seat, amount, recorded_by_caller=True)
    except LifeStateError as exc:
        raise CastProposalError(
            "The selected life payment is no longer payable",
            status="unpayable",
            reason="life_cost_unpayable",
        ) from exc
    host._log(
        proposal.seat,
        "cost.life",
        f"{proposal.seat} paid {amount} life to cast {card.printed_name}.",
        {
            "object": card.ref,
            "amount": amount,
            "cost_option": selected_option["id"],
        },
        importance=1,
        changed_players=[proposal.seat],
    )


def _pay_fixed_life_additional_cost(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    selected_option: Mapping[str, Any],
    amount: int,
) -> None:
    from ..cast_activation_life_prohibition import cast_activate_life_payment_prohibited

    if amount and cast_activate_life_payment_prohibited(host, proposal.seat):
        raise CastProposalError(
            "Players can't pay life to cast spells",
            status="unpayable",
            reason="life_payment_prohibited",
        )
    try:
        pay_life_cost(host, proposal.seat, amount, recorded_by_caller=True)
    except LifeStateError as exc:
        raise CastProposalError(
            "The fixed life payment is no longer payable",
            status="unpayable",
            reason="life_cost_unpayable",
        ) from exc
    host._log(
        proposal.seat,
        "cost.life",
        f"{proposal.seat} paid {amount} life to cast {card.printed_name}.",
        {
            "object": card.ref,
            "amount": amount,
            "cost_option": selected_option["id"],
        },
        importance=1,
        changed_players=[proposal.seat],
    )


def _pay_cast_choice_life_costs(host, proposal, card, selected_option) -> None:
    from ...targeted_spell_costs import targeted_spell_life_payment
    from .optional_life_costs import alternate_cast_life_amount

    if alternate_life := alternate_cast_life_amount(selected_option):
        _pay_fixed_life_additional_cost(host, proposal, card, selected_option, alternate_life)
    if printed_life := printed_phyrexian_life_payment(selected_option):
        _pay_fixed_life_additional_cost(host, proposal, card, selected_option, printed_life)
    if optional_life := optional_life_cost_amount(selected_option):
        _pay_fixed_life_additional_cost(host, proposal, card, selected_option, optional_life)
    if targeted_life := targeted_spell_life_payment(selected_option):
        _pay_fixed_life_additional_cost(host, proposal, card, selected_option, targeted_life)


def _commit_counter_placement_additional_cost(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
    card: Any,
    selected_option: Mapping[str, Any],
    selected: Mapping[str, Any],
    blight_payment: BlightCastPayment | None,
) -> str:
    raw_costs = selected_option.get("additional_costs")
    cost_position = selected.get("cost_position")
    if (
        not isinstance(raw_costs, list)
        or type(cost_position) is not int
        or cost_position < 0
        or cost_position >= len(raw_costs)
        or set(selected) != {"kind", "card", "cost_position"}
    ):
        raise CastProposalError(
            "The counter additional-cost selection is malformed",
            reason="additional_cost_malformed",
        )
    try:
        cost = fixed_counter_additional_cost(raw_costs[cost_position])
    except AdditionalCostError as exc:
        raise CastProposalError(
            str(exc), reason="additional_cost_malformed"
        ) from exc
    if cost is None or len(raw_costs) != 1:
        raise CastProposalError(
            "The counter additional cost is outside the represented family",
            reason="additional_cost_unsupported",
        )
    selected_ref = selected.get("card")
    if (
        type(selected_ref) is not str
        or selected_ref
        not in fixed_counter_cost_candidates(
            host,
            actor=proposal.seat,
            cost=cost,
        )
    ):
        raise CastProposalError(
            "The selected counter-cost creature is no longer legal",
            status="unpayable",
            reason="counter_cost_unpayable",
        )
    paid = host._resolve_object(
        proposal.seat,
        selected_ref,
        zones={"battlefield"},
        controlled_only=True,
    )
    payment_id = str(
        response.get("_mana_payment_id") or proposal.fingerprint
    )
    event_id = (
        f"counter.cost:{payment_id}:{proposal.card_ref}:additional:{cost_position}"
    )
    raw_journal = response.get("_mana_replacement_selections") or {}
    allowed_events = {event_id}
    if cost.schema_version == 2:
        from ...mana_mode_effects import mana_result_event_belongs_to_payment

        if blight_payment is None or not blight_payment.matches_payer(paid):
            raise CastProposalError("The selected Blight payer changed", reason="stale_blight_cast_payment")
        event_id = blight_payment.event_id(payment_id)
        allowed_events = {event_id}
        if isinstance(raw_journal, Mapping):
            allowed_events.update(key for key in raw_journal if mana_result_event_belongs_to_payment(key, payment_id))
    if not isinstance(raw_journal, Mapping) or set(raw_journal) - allowed_events:
        raise CastProposalError(
            "The casting replacement journal is malformed",
            reason="replacement_journal_malformed",
        )
    selections = raw_journal.get(event_id) or ()
    if not isinstance(selections, (list, tuple)):
        raise CastProposalError(
            "The casting replacement selections are malformed",
            reason="replacement_journal_malformed",
        )
    try:
        prepared = prepare_counter_placements(
            host,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=paid.object_id,
                    counter_name=cost.counter_name,
                    amount=cost.amount,
                    placing_player=proposal.seat,
                    source_ref=proposal.card_ref if blight_payment is not None else card.ref,
                    effect_generated=False,
                ),
            ),
            selections=tuple(selections),
            event_ids=(event_id,),
            for_cost=True,
        )
        results = commit_prepared_counter_placements(
            host,
            prepared,
            reason=f"{card.printed_name} additional casting cost",
            log=False,
        )
    except CounterPlacementError as exc:
        raise CastProposalError(
            str(exc),
            status="unpayable",
            reason="counter_cost_placement",
        ) from exc
    if len(results) != 1:
        raise CastProposalError(
            "The counter additional cost did not produce one result",
            reason="counter_cost_placement",
        )
    if blight_payment is not None:
        from ...semantic_choices.blight import complete_cast_blight
        complete_cast_blight(host, blight_payment, proposal.seat, cost.amount)
    result = results[0]
    host._log(
        proposal.seat,
        "cost.counter_placement",
        f"{proposal.seat} put {result.placed} {result.counter_name} "
        f"counter(s) on {paid.ref} to cast {card.printed_name}.",
        {
            "spell": card.ref,
            "object": paid.ref,
            "counter": result.counter_name,
            "requested": result.requested,
            "placed": result.placed,
            "replacement_event": event_id,
        },
        importance=1,
        changed_objects=[paid.object_id],
        changed_players=[proposal.seat],
    )
    return paid.ref


def _fixed_zone_change_commit_entries(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
    selected_option: Mapping[str, Any],
    selected: Mapping[str, Any],
) -> list[tuple[Any, str, str, str, dict[str, Any], list[str], Any, str, tuple]]:
    paid_cards, cost, replacement_journals = (
        _resolve_fixed_zone_change_additional_cost(
            host,
            proposal,
            response,
            selected_option,
            selected,
        )
    )
    return [
        (
            paid,
            paid.zone,
            paid.controller,
            paid.logical_object_id,
            copy.deepcopy(host._effective_card_data(paid)),
            [
                host.state.cards[attachment_id].ref
                for attachment_id in paid.attachments
                if attachment_id in host.state.cards
            ],
            cost if cost.log_kind == "discard" else cost.log_kind,
            cost.destination_zone,
            replacement_journals.get(paid.ref, ()),
        )
        for paid in paid_cards
    ]


def _ordinary_card_cost_commit_entries(
    host: CastCommitHost,
    proposal: CastProposal,
    selected: Mapping[str, Any],
) -> list[
    tuple[Any, str, str, str, dict[str, Any], list[str], str, str, tuple]
]:
    """Snapshot ordinary discard, sacrifice, or Delve card movements."""

    kind = str(selected["kind"])
    zone = (
        "hand"
        if kind == "discard"
        else "graveyard"
        if kind == "delve"
        else "battlefield"
    )
    destination = "exile" if kind == "delve" else "graveyard"
    entries = []
    for ref in selected.get("cards", []):
        paid = host._resolve_object(
            proposal.seat,
            str(ref),
            zones={zone},
            controlled_only=zone == "battlefield",
            owned_only=zone != "battlefield",
        )
        entries.append(
            (
                paid,
                paid.zone,
                paid.controller,
                paid.logical_object_id,
                copy.deepcopy(host._effective_card_data(paid)),
                [
                    host.state.cards[attachment_id].ref
                    for attachment_id in paid.attachments
                    if attachment_id in host.state.cards
                ],
                kind,
                destination,
                (),
            )
        )
    return entries


def _commit_additional_costs(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
    card: Any,
    selected_option: Mapping[str, Any],
    *, program: Any, blight_payment: BlightCastPayment | None,
) -> _AdditionalCostCommit:
    result = _AdditionalCostCommit([], [], {}, {}, [], [])
    capabilities = program.capability_dependencies if program is not None else ()
    required_paid_facts = PAID_SACRIFICE_FACT_FIELDS.keys() & set(capabilities)
    if program is not None:
        from ..paid_exile_creature_power import PAID_EXILE_POWER_FIELD, is_paid_exile_power_damage

        if any(is_paid_exile_power_damage(row) for row in program.effects):
            required_paid_facts = required_paid_facts | {PAID_EXILE_POWER_FIELD}
    if commit_whole_zone_costs(host, proposal, response, card, selected_option, program, result, required_paid_facts):
        return result
    selected_exile = selected_option.get("selected_exile_card")
    if selected_exile:
        exiled = host._resolve_object(
            proposal.seat,
            str(selected_exile),
            zones={"hand"},
            owned_only=True,
        )
        host.move_card(
            exiled.object_id,
            "exile",
            reason=f"{card.printed_name} alternate cost",
            semantic_events=True,
        )
    for additional in selected_option.get("additional_costs", []):
        try:
            fixed_life = fixed_life_payment_additional_cost(additional)
        except AdditionalCostError as exc:
            raise CastProposalError(
                str(exc), reason="additional_cost_malformed"
            ) from exc
        if fixed_life is not None:
            _pay_fixed_life_additional_cost(
                host,
                proposal,
                card,
                selected_option,
                fixed_life.amount,
            )
            continue
        declared_life = announced_x_life_additional_cost(additional)
        if declared_life is not None:
            amount = declared_life.amount_for(selected_option.get('announced_additional_x'))
            if amount != announced_cost_x(response.get('x')):
                raise CastProposalError('Declared life X changed before commit', reason='stale_additional_x')
            _pay_fixed_life_additional_cost(host, proposal, card, selected_option, amount)
            continue
        if additional.get("kind") == "life_x":
            _pay_life_additional_cost(
                host, proposal, response, card, selected_option
            )
    commit_paid_entry_copy_exile(host, proposal.seat, card, selected_option)
    selections = list(selected_option.get("selected_additional_costs", []))
    pledged_hand = selected_hand_credit_objects(host, proposal, card, program, selected_option)
    if not selections and not pledged_hand:
        if required_paid_facts:
            message = ('The paid creature selection is missing' if PAID_SACRIFICE_STAT_CAPABILITY in required_paid_facts
                       else 'The paid sacrifice is missing')
            raise CastProposalError(message, reason='paid_sacrifice_missing')
        return result
    result.source_snapshots = [
        copy.deepcopy(source)
        for source in host._semantic_event_sources()
    ]
    result.source_zones = {
        source.object_id: source.zone for source in result.source_snapshots
    }
    result.source_characteristics = {
        source.object_id: copy.deepcopy(
            host._effective_card_data(source)
        )
        for source in result.source_snapshots
    }
    if pledged_hand:
        commit_hand_credit_payment(host, proposal, card, pledged_hand, result)
    if commit_granted_escape_zone_costs(
        host, proposal, response, card, result, selected_option, required_paid_facts,
        resolve_entries=_fixed_zone_change_commit_entries,
    ):
        return result
    from .additional_zone_costs import ordered_discard_sacrifice_selections
    cost_schema = program.cost_schema if program is not None else None
    try:
        retrace_cost_schema = retrace_discard_sacrifice_schema(
            selected_option, (cost_schema or {}).get('additional_costs', ()))
        ordered = ordered_discard_sacrifice_selections(selected_option, retrace_cost_schema or cost_schema, response)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="additional_cost_malformed") from exc
    if ordered:
        commit_ordered_zone_costs(host, proposal, response, card, result, selected_option, ordered,
                                  required_paid_facts, resolve_entries=_fixed_zone_change_commit_entries)
        return result
    changes = []
    for selected in selections:
        kind = str(selected["kind"])
        from ..random_discard_additional_cost import RANDOM_SPELL_COST_KIND,ordinary_random_spell_cost_selection
        if kind==RANDOM_SPELL_COST_KIND:
            normalized,selection=ordinary_random_spell_cost_selection(host,proposal,response,selected_option,selected)
            changes.extend(_fixed_zone_change_commit_entries(host,proposal,response,normalized,selection));continue
        if kind==REVEAL_ADDITIONAL_COST_KIND:continue
        if kind == BEHOLD_ADDITIONAL_COST_KIND:
            from .behold_costs import commit_linked_behold_cost

            commit_linked_behold_cost(host, proposal, card, result, selected, selected_option, response)
            continue
        if kind == "counter_placement":
            result.paid_refs.append(
                _commit_counter_placement_additional_cost(
                    host,
                    proposal,
                    response,
                    card,
                    selected_option,
                    selected,
                    blight_payment,
                )
            )
            continue
        if kind == ZONE_CHANGE_COST_KIND:
            changes.extend(
                _fixed_zone_change_commit_entries(
                    host, proposal, response, selected_option, selected
                )
            )
            continue
        changes.extend(
            _ordinary_card_cost_commit_entries(host, proposal, selected)
        )
    commit_card_cost_changes(
        host, proposal, card, result, changes,
        required_paid_facts=required_paid_facts,
    )
    return result


PROCESS_DRAW_HOLD_ANNOTATION = "process_draw_hold"
_MIRACLE_DISPATCH_EVENT = MIRACLE_TRIGGER_EVENT.removesuffix(".self")
_DEFERRED_DRAW_SEMANTIC_EVENTS = frozenset({
    "card.draw.revealed_by_source",
    _MIRACLE_DISPATCH_EVENT,
})
FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD = "face_down_exile_quality_constraint"
_FACE_DOWN_EXILE_QUALITY_FIELDS = frozenset({
    "required_types_any",
    "min_mana_value",
    "max_mana_value",
})


def _normalize_deferred_draw_event(
    event: str,
    context: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    if type(event) is not str or not event or not isinstance(context, Mapping):
        raise ValueError("Deferred draw semantic event must be (event_name, mapping)")
    normalized = _MIRACLE_DISPATCH_EVENT if event == MIRACLE_TRIGGER_EVENT else event
    if normalized not in _DEFERRED_DRAW_SEMANTIC_EVENTS:
        raise ValueError(f"Unsupported deferred draw semantic event: {event!r}")
    return normalized, copy.deepcopy(dict(context))


@dataclass(slots=True)
class _ProcessDrawHoldFrame:
    process_kind: str
    process_id: str
    holds: list[PendingProcessDrawHold] = field(default_factory=list)
    deferred_events: list[tuple[PendingProcessDrawHold, str, dict[str, Any]]] = field(default_factory=list)
    resolved_holds: tuple[PendingProcessDrawHold, ...] = ()
    newly_revealed: tuple[PendingProcessDrawHold, ...] = ()


_ACTIVE_PROCESS_DRAW_HOLDS: ContextVar[tuple[_ProcessDrawHoldFrame, ...]] = ContextVar(
    "active_process_draw_holds",
    default=(),
)


def active_process_draw_hold() -> _ProcessDrawHoldFrame | None:
    """Return the innermost active CR 121.8 cast/activation draw-hold frame, if any."""
    frames = _ACTIVE_PROCESS_DRAW_HOLDS.get()
    return frames[-1] if frames else None


def queue_deferred_process_draw_event(
    hold: PendingProcessDrawHold,
    event: str,
    context: Mapping[str, Any],
) -> bool:
    """Attach a deferred CR 121.8 reveal/miracle semantic event to the active hold frame."""
    frame = active_process_draw_hold()
    if frame is None or frame.process_kind != hold.process_kind or frame.process_id != hold.process_id:
        return False
    if not hold.reveal_requested:
        raise ValueError("Deferred draw semantic events require reveal_requested=True")
    normalized, payload = _normalize_deferred_draw_event(event, context)
    frame.deferred_events.append((hold, normalized, payload))
    return True


def hold_drawn_card_for_active_process(
    host: Any,
    player: str,
    card: Any,
    *,
    reveal_requested: bool = False,
    deferred_semantic_events: Sequence[tuple[str, Mapping[str, Any]]] = (),
) -> PendingProcessDrawHold | None:
    """Keep a card drawn during an active cast/activation face down per CR 121.8."""
    frame = active_process_draw_hold()
    if frame is None:
        return None
    if deferred_semantic_events and not reveal_requested:
        raise ValueError("Deferred draw semantic events require reveal_requested=True")
    normalized_events = [
        _normalize_deferred_draw_event(event, context)
        for event, context in deferred_semantic_events
    ]
    hold = hold_draw_during_process(
        player,
        process_kind=frame.process_kind,
        process_id=frame.process_id,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        ref=card.ref,
        reveal_requested=reveal_requested,
    )
    frame.holds.append(hold)
    for event, payload in normalized_events:
        frame.deferred_events.append((hold, event, payload))
    card.face_down = True
    card.revealed_to = []
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, dict):
        annotations[PROCESS_DRAW_HOLD_ANNOTATION] = hold.to_dict()
    return hold


def _card_process_draw_hold(card: Any) -> PendingProcessDrawHold | None:
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return None
    raw = annotations.get(PROCESS_DRAW_HOLD_ANNOTATION)
    if not isinstance(raw, Mapping):
        return None
    return PendingProcessDrawHold.from_dict(raw)


def is_card_held_face_down_by_process(card: Any) -> bool:
    hold = _card_process_draw_hold(card)
    return hold is not None and not hold.resolved


def held_draw_characteristics(card: Any, underlying: Mapping[str, Any]) -> Mapping[str, Any]:
    hold = _card_process_draw_hold(card)
    if hold is None:
        return underlying
    return characteristics_for_held_draw(hold, underlying)


def can_pay_cost_with_process_draw(card: Any, *, requires_characteristics: bool) -> bool:
    hold = _card_process_draw_hold(card)
    if hold is None:
        return True
    return can_pay_characteristic_cost_with_held_draw(
        hold,
        requires_characteristics=requires_characteristics,
    )


def project_process_draw_for_viewer(
    card: Any,
    *,
    viewer: str,
    underlying: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    hold = _card_process_draw_hold(card)
    if hold is None:
        return None
    return project_held_draw_for_viewer(hold, viewer=viewer, underlying=underlying)


def _release_process_draw_holds(
    host: Any,
    frame: _ProcessDrawHoldFrame,
    *,
    outcome: str,
) -> None:
    pending_events = list(frame.deferred_events)
    frame.deferred_events.clear()
    if not frame.holds:
        return
    updated, newly_revealed = resolve_held_draws_for_process(
        tuple(frame.holds),
        process_kind=frame.process_kind,
        process_id=frame.process_id,
        outcome=outcome,
    )
    frame.resolved_holds = updated
    frame.newly_revealed = newly_revealed
    revealed_keys = {(hold.object_id, hold.logical_object_id) for hold in newly_revealed}
    released_revealed_keys: set[tuple[str, str]] = set()
    prior_revealed_by_key: dict[tuple[str, str], list[str]] = {}
    state = getattr(host, "state", None)
    cards = getattr(state, "cards", None)
    players = getattr(state, "players", None)
    all_seats = sorted(players) if isinstance(players, Mapping) else []
    log = getattr(host, "_log", None)
    for hold in updated:
        card = cards.get(hold.object_id) if isinstance(cards, Mapping) else None
        if card is None or getattr(card, "logical_object_id", None) != hold.logical_object_id:
            continue
        card.face_down = False
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, dict):
            annotations.pop(PROCESS_DRAW_HOLD_ANNOTATION, None)
        hold_key = (hold.object_id, hold.logical_object_id)
        if hold_key in revealed_keys:
            released_revealed_keys.add(hold_key)
            prior_revealed = list(getattr(card, "revealed_to", None) or ())
            prior_revealed_by_key[hold_key] = prior_revealed
            card.revealed_to = sorted({*prior_revealed, *all_seats})
            if callable(log):
                log(
                    hold.player,
                    "card.draw.reveal",
                    f"{hold.player} revealed {card.printed_name}.",
                    {
                        "object": card.ref,
                        "card": card.printed_name,
                        "source": frame.process_id,
                        "reason": f"deferred_reveal:{frame.process_kind}",
                    },
                    **(({"visibility": all_seats} if all_seats else {})),
                    importance=2,
                    changed_objects=[card.object_id],
                    changed_players=[hold.player],
                )
        elif outcome == "reversed":
            card.revealed_to = []
    if outcome == "completed" and pending_events:
        deferred_event_names_by_key: dict[tuple[str, str], set[str]] = {}
        for hold, event, _context in pending_events:
            deferred_event_names_by_key.setdefault(
                (hold.object_id, hold.logical_object_id), set()
            ).add(event)
        dispatch = getattr(host, "_dispatch_semantic_event", None)
        if callable(dispatch):
            for hold, event, context in pending_events:
                if (hold.object_id, hold.logical_object_id) in released_revealed_keys:
                    dispatch(event, copy.deepcopy(context))
        if isinstance(cards, Mapping):
            for hold_key in released_revealed_keys:
                if deferred_event_names_by_key.get(hold_key) == {_MIRACLE_DISPATCH_EVENT}:
                    card = cards.get(hold_key[0])
                    if card is not None and getattr(card, "logical_object_id", None) == hold_key[1]:
                        card.revealed_to = prior_revealed_by_key.get(hold_key, [])


@contextmanager
def process_draw_hold_scope(
    host: Any,
    *,
    process_kind: str,
    process_id: str,
) -> Iterator[_ProcessDrawHoldFrame]:
    """Track and release CR 121.8 face-down draw holds across cast/activation."""
    frame = _ProcessDrawHoldFrame(process_kind=process_kind, process_id=process_id)
    token = _ACTIVE_PROCESS_DRAW_HOLDS.set((*_ACTIVE_PROCESS_DRAW_HOLDS.get(), frame))
    outcome = "completed"
    try:
        yield frame
    except BaseException:
        outcome = "reversed"
        raise
    finally:
        _ACTIVE_PROCESS_DRAW_HOLDS.reset(token)
        _release_process_draw_holds(host, frame, outcome=outcome)


def _face_down_method_spec_from_details(
    details: Mapping[str, Any],
) -> FixedManaMorphSpec | VariableXFaceDownMethodSpec | None:
    cast_method = details.get("cast_method")
    if cast_method not in FACE_DOWN_CAST_METHODS:
        return None
    descriptor_field = (
        "morph" if cast_method == MORPH_CAST_METHOD else "face_down_method"
    )
    reason = (
        "morph_contract_malformed"
        if cast_method == MORPH_CAST_METHOD
        else "face_down_method_contract_malformed"
    )
    raw = details.get(descriptor_field) or {}
    try:
        if isinstance(raw, Mapping) and type(raw.get("schema_version")) is int and raw.get("schema_version") == 4:
            method_spec = VariableXFaceDownMethodSpec.from_dict(raw)
        else:
            method_spec = FixedManaMorphSpec.from_dict(raw)
    except MorphError as exc:
        raise CastProposalError(str(exc), reason=reason) from exc
    if method_spec.method != cast_method:
        raise CastProposalError(
            "Face-down method descriptor changed before commit",
            reason=reason,
        )
    return method_spec


def _cast_lifecycle_stack_specs(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    selected_option: Mapping[str, Any],
) -> tuple[FixedCastLifecycleSpec | None, FixedCastLifecycleSpec | None]:
    card=prospective_cast_card(host,card,proposal.face)
    rebound = (
        compiled_fixed_cast_lifecycle_spec(
            host,
            card,
            FixedCastLifecycleKind.REBOUND,
        )
        if proposal.origin == "hand"
        else None
    )
    raw = selected_option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    selected = (
        FixedCastLifecycleSpec.from_dict(raw)
        if isinstance(raw, Mapping)
        else None
    )
    return selected, rebound


def _mark_selected_cast_lifecycle(
    card: Any,
    spec: FixedCastLifecycleSpec | None,
    rebound: FixedCastLifecycleSpec | None,
) -> None:
    if spec is not None and spec.kind in {
        FixedCastLifecycleKind.AFTERMATH,
        FixedCastLifecycleKind.ESCAPE,
        FixedCastLifecycleKind.JUMP_START,
    }:
        mark_card_fixed_cast_lifecycle(card, spec)
        return
    if rebound is not None:
        mark_card_fixed_cast_lifecycle(card, rebound)


def _cast_provenance_context(
    proposal: CastProposal,
    spent: Mapping[str, int],
    *, state: Any, record: Any, card: Any,
) -> dict[str, Any]:
    return {
        **adventure_stack_context(state,record,card),
        **omen_stack_context(record, card, cast_face_version=getattr(state, "cast_face_offers_version", None)),
        "cast_origin": proposal.origin,
        "mana_spent_total": sum(
            int(amount)
            for amount in spent.values()
            if type(amount) is int and amount > 0
        ),
    }


def _default_spell_destination(type_line: str) -> str:
    permanent_types = {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "planeswalker",
    }
    return (
        "battlefield"
        if permanent_types.intersection(type_line.casefold().split())
        else "graveyard"
    )


def _mark_compleated_choices(card, record, option):
    # Exactly two life per printed P choice. Other life costs and actual
    # changes to the player's life total do not count toward CR 702.150a.
    life = printed_phyrexian_life_payment(option)
    if life and any(str(word).casefold() == "compleated" for word in record.keywords):
        card.annotations["compleated_life_symbols"] = {
            "object": card.logical_object_id, "count": life // 2,
        }


def _spell_mana_colors(spent: Mapping[str, int]) -> tuple[str, ...]:
    return tuple(
        color
        for color in "WUBRG"
        if type(spent.get(color, 0)) is int and spent.get(color, 0) > 0
    )


def _create_spell_item(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    record: Any,
    program: Any,
    selected_option: Mapping[str, Any],
    details: Mapping[str, Any],
    spent: Mapping[str, int],
    costs: _AdditionalCostCommit,
    *, preparing: bool = False, existing_item: StackItem | None = None,
) -> StackItem:
    lifecycle_spec, rebound = _cast_lifecycle_stack_specs(
        host, proposal, card, selected_option
    )
    if not preparing:
        card.annotations.pop("temporary_play_permission", None)
    if existing_item is None:
        from ...opponent_library_exile import consume_free_one_batch
        from ..random_hand_exile_cast import commit_cast as commit_random_hand_exile_cast
        if card.zone == "exile":
            commit_random_hand_exile_cast(host.state, proposal.seat, card)
        consume_free_one_batch(host.state, proposal.seat, card)
        from ..memory_vampire import (
            MEMORY_VAMPIRE_MARKER_FIELD,
            mark_memory_vampire_free_cast,
        )
        memory_vampire_marker = (
            copy.deepcopy(card.annotations[MEMORY_VAMPIRE_MARKER_FIELD])
            if mark_memory_vampire_free_cast(card, proposal, selected_option)
            else None
        )
        from ..bilbo_thief_in_the_night import (
            OPTION_FIELD as BILBO_OPTION_FIELD,
            BilboGraveyardCastPermission,
            mark_bilbo_graveyard_cast,
        )
        raw_bilbo = (
            selected_option.get(BILBO_OPTION_FIELD)
            if isinstance(selected_option, Mapping)
            else None
        )
        if raw_bilbo is not None:
            from ...errors import GameRuleError

            try:
                bilbo_perm = BilboGraveyardCastPermission.from_dict(raw_bilbo)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            if (
                getattr(proposal, "origin", None) != "graveyard"
                or card.zone != "graveyard"
                or card.owner != proposal.seat
                or bilbo_perm.controller != proposal.seat
                or bilbo_perm.card_ref != card.ref
                or bilbo_perm.logical_object_id != card.logical_object_id
            ):
                raise GameRuleError(
                    "Bilbo graveyard cast marker does not match the committed graveyard card"
                )
        if card.zone == "graveyard":
            from ...turn_history import record_graveyard_departure

            record_graveyard_departure(host, card, "stack")
        host._remove_from_zone(card)
        host._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = proposal.seat
        card.active_face = proposal.face
        from .face_queries import selected_copy_annotations
        card.annotations = selected_copy_annotations(card, record, proposal.face)
        if memory_vampire_marker is not None:
            card.annotations[MEMORY_VAMPIRE_MARKER_FIELD] = memory_vampire_marker
        if raw_bilbo is not None:
            mark_bilbo_graveyard_cast(card, proposal, selected_option)
    from .characteristic_methods import commit_cast_characteristics
    if existing_item is None:
        commit_cast_characteristics(card,details)
        if str(selected_option.get("kind") or "").casefold() == KICKER_MECHANIC_ID:
            mark_card_kicked(card)
    from ...zone_object_state import mark_multikicker_paid, mark_paired_kicker_paid
    if existing_item is None:
        mark_multikicker_paid(card, multikicker_cast_context(selected_option))
        mark_paired_kicker_paid(card, selected_option)
        _mark_compleated_choices(card, record, selected_option)
        if is_flashback_cast_option(selected_option):
            mark_card_flashed_back(card)
        from ...harmonize import FINGERPRINT as HARMONIZE_FINGERPRINT
        from ...zone_object_state import mark_card_harmonized

        if HARMONIZE_FINGERPRINT in selected_option:
            mark_card_harmonized(card)
        from .beam_me_up import mark_card_beamed_up

        mark_card_beamed_up(card, selected_option)
        _mark_selected_cast_lifecycle(card, lifecycle_spec, rebound)
    method_spec = _face_down_method_spec_from_details(details)
    if method_spec is not None and existing_item is None:
        mark_card_face_down_for_morph(
            card,
            controller=proposal.seat,
            spec=method_spec,
        )
    destination = _default_spell_destination(proposal.type_line)
    destination, lifecycle_context = fixed_cast_lifecycle_stack_fields(
        selected_option,
        destination,
        rebound=rebound,
    )
    from .beam_me_up import beam_me_up_stack_context

    beam_context = beam_me_up_stack_context(selected_option)
    if beam_context:
        destination = "exile"
        lifecycle_context = {**lifecycle_context, **beam_context}
    ref = existing_item.ref if existing_item is not None else host._next_ref("S")
    from ...next_spell_costs import consume_next_spell_rules
    from ..paid_discard_damage import paid_discard_cast_context
    used_improvise,used_uncounterable,next_payments=consume_next_spell_rules(host,proposal,card,preparing=preparing)
    # Face-down casting suppresses printed abilities, never external protection.
    intrinsic_uncounterable = method_spec is None and oracle_has_intrinsic_counter_prohibition(
        host.semantics,
        record.oracle_id,
        current_trusted=host.semantic_program_is_current_trusted,
    )
    quality_constraint = _extract_face_down_exile_quality_constraint(selected_option, details)
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell",
        controller=proposal.seat,
        label=(
            MORPH_FACE_DOWN_LABEL
            if method_spec is not None
            else card.active_face or record.name
        ),
        card_object_id=card.object_id,
        semantic_key=proposal.semantic_key,
        targets=list(proposal.targets),
        modes=list(details.get("selected_modes") or []),
        x_value=details.get("x_value"),
        chosen_face=card.active_face,
        notes=str(details.get("note") or ""),
        default_destination=destination,
        visibility=list(host.seats),
        mana_colors_spent=_spell_mana_colors(spent),
        mana_spent_counts=capture_spell_mana_counts(host.state.spell_mana_counts_version,card,spent),
        context={**declared_spell_context(proposal,details,selected_option,costs,
            provenance=_cast_provenance_context(proposal,spent,state=host.state,record=record,card=card),
            lifecycle_context=lifecycle_context,method_spec=method_spec,used_uncounterable=used_uncounterable,
            intrinsic_uncounterable=intrinsic_uncounterable,used_improvise=used_improvise,next_payments=next_payments),
            **paid_alternative_cast_context(host,card,selected_option),
            **({} if preparing else paid_discard_cast_context(host, program, costs)),
            **impending_payment_context(selected_option),
            **({FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD: copy.deepcopy(quality_constraint)}
               if quality_constraint is not None else {}),
            **({} if preparing else consume_paid_mana_protection(host.state.players[proposal.seat].stats))},
    )


def _record_cast(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    item: StackItem,
    spent: Mapping[str, int],
    activations: Sequence[Mapping[str, Any]],
    selected_option: Mapping[str, Any],
    costs: _AdditionalCostCommit,
    *, action_window: ActionWindow | None,
) -> None:
    host._log(
        proposal.seat,
        "stack.cast",
        f"{proposal.seat} cast {item.ref} {item.label}.",
        {
            "stack": item.ref,
            **({"action_window": action_window.to_dict()} if action_window is not None else {}),
            "object": card.ref,
            "colors": [
                str(value).upper()
                for value in host._effective_card_data(card).get("colors", [])
            ],
            "from": proposal.origin,
            "requirements": thaw_json(proposal.requirements),
            "payment": {key: value for key, value in spent.items() if value},
            "mana_sources": [
                {
                    "source": activation.get("source_ref")
                    or activation.get("source"),
                    "bundle": activation.get("bundle"),
                }
                for activation in activations
            ],
            "targets": item.targets,
            "modes": item.modes,
            "x": item.x_value,
            "commander_tax": thaw_json(proposal.details).get("commander_tax", 0),
            "cost_option": proposal.cost_option_id,
            "exiled_for_cost": selected_option.get("selected_exile_card"),
            "additional_cost_objects": costs.paid_refs,
            "tap_cost_objects": list(proposal.tap_cost_refs),
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[proposal.seat],
    )


def _prior_controller_spell_count(
    host: CastCommitHost,
    controller: str,
) -> int:
    """Snapshot the current caster's public spell count before this cast."""

    if host.state.turn_history is not None:
        return sum(
            event.actor == controller
            for event in host._current_turn_history("spell_cast")
        )
    return sum(
        event.code == "stack.cast"
        and event.actor == controller
        and event.turn_sequence == host.state.turn_sequence
        for event in host.state.events
    )


def _dispatch_paid_zone_change_events(host, card, costs, trigger_batch):
    for (
        paid,
        origin,
        controller,
        logical_id,
        data,
        attachments,
        destination,
        transition_kind,
    ) in costs.deferred_events:
        arrival = costs.deferred_event_arrivals.get((paid.object_id, logical_id))
        if arrival is not None and paid.logical_object_id != arrival[2]:
            # A later cost in the same payment moved the same physical card again
            # (e.g. Escape exiling a card discarded earlier in payment). Dispatch
            # the earlier event against its committed arrival incarnation.
            from dataclasses import replace as _replace
            from ...zone_transitions import ZoneTransitionOwner
            from ...zone_transition_model import ZoneDepartureSnapshot
            arrival_zone, arrival_zcc, arrival_lid, arrival_counters = arrival
            if (arrival_zone != destination or paid.zone_change_counter <= arrival_zcc):
                raise StateInvariantError("Deferred paid zone arrival does not precede current incarnation")
            snapshot_card = _replace(
                paid, zone=arrival_zone, zone_change_counter=arrival_zcc,
                counters=dict(arrival_counters),
            )
            ZoneTransitionOwner(host).dispatch_zone_change_events(
                snapshot_card,
                departure=ZoneDepartureSnapshot.from_event_sources(
                    origin=origin, controller=controller, logical_object_id=logical_id,
                    characteristics=data, counters=None, attachments=attachments, attached_to=None,
                    cast_option=None,
                    sources=costs.source_snapshots, source_zones=costs.source_zones,
                    source_characteristics=costs.source_characteristics,
                ),
                destination=destination,
                reason=f"{card.printed_name} additional cost",
                transition_kind=transition_kind,
                trigger_batch=trigger_batch,
                history_pre_recorded=paid.object_id in costs.pre_recorded_zone_history_ids,
                superseded_arrival_of=paid,
                **({"discard_was_revealed": True} if transition_kind is ZoneTransitionKind.DISCARD
                   and logical_id in costs.paid_discard_reveals else {}),
            )
            continue
        host._dispatch_zone_change_events(
            paid,
            origin=origin,
            destination=destination,
            origin_controller=controller,
            origin_logical_object_id=logical_id,
            origin_data=data,
            origin_attachments=attachments,
            departure_sources=costs.source_snapshots,
            departure_source_zones=costs.source_zones,
            departure_source_characteristics=(
                costs.source_characteristics
            ),
            reason=f"{card.printed_name} additional cost",
            transition_kind=transition_kind,
            trigger_batch=trigger_batch,
            history_pre_recorded=paid.object_id in costs.pre_recorded_zone_history_ids,
            **({"discard_was_revealed": True} if transition_kind is ZoneTransitionKind.DISCARD
               and logical_id in costs.paid_discard_reveals else {}),
        )


def _validate_cast_targets(item, proposal):
    # Both Ward and cast observers must see only explicitly announced refs.
    if tuple(item.targets) != tuple(proposal.targets):
        raise CastProposalError("Announced targets changed during payment", reason="stale_cast_declaration")


def _dispatch_cast_events(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    item: StackItem,
    program: Any,
    costs: _AdditionalCostCommit,
    *,
    prior_spell_count: int,
    prior_controller_spell_count: int,
    payment_triggers: list[StackItem],
    mana_allocations: Sequence[ManaPoolAllocation],
    graveyard_departure,
) -> None:
    treasure_spent = treasure_mana_spent(host.state, mana_allocations)
    recorded_treasure_spent = (
        treasure_spent if getattr(host.state.turn_history, "treasure_cast_history_version", None) == 1 else None
    )
    trigger_batch = [*payment_triggers, *cascade_trigger_items(
        host, spell=item, card=card, treasure_spent=recorded_treasure_spent,
    )]
    trigger_batch.extend(replicate_trigger_items(host, spell=item, card=card, program=program))
    trigger_batch.extend(conspire_trigger_items(host, spell=item, card=card, program=program))
    trigger_batch.extend(sacrifice_cast_copy_trigger_items(host, spell=item, card=card, program=program, committed_costs=costs))
    from ...commander_cast_copies import commander_cast_copy_trigger_items
    trigger_batch.extend(commander_cast_copy_trigger_items(host, spell=item, card=card, program=program))
    from ..unbound_flourishing import (
        COPY_MARKER_FIELD,
        COPY_X_OPERATION,
        DOUBLE_MARKER_FIELD,
        DOUBLE_X_OPERATION,
        MECHANIC as UNBOUND_MECHANIC,
        UNBOUND_NAME,
        unbound_flourishing_cast_trigger_descriptors,
    )
    uf_descriptors = unbound_flourishing_cast_trigger_descriptors(host, spell=item, card=card)
    if uf_descriptors:
        cards_by_ref = {
            str(getattr(src, "ref", "")): src
            for src in getattr(getattr(host, "state", None), "cards", {}).values()
        }
        for desc in uf_descriptors:
            src_card = cards_by_ref.get(desc.get("source_ref", ""))
            ref = host._next_ref("S")
            is_double = desc.get("op") == DOUBLE_X_OPERATION
            trigger_batch.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=desc["controller"],
                    label=(
                        f"{UNBOUND_NAME} — double X"
                        if is_double
                        else f"{UNBOUND_NAME} — copy {item.label}"
                    ),
                    source_object_id=(
                        src_card.object_id if src_card is not None else card.object_id
                    ),
                    semantic_key=(
                        f"{UNBOUND_MECHANIC}:double_x"
                        if is_double
                        else f"{UNBOUND_MECHANIC}:copy_spell"
                    ),
                    visibility=list(host.seats),
                    context={
                        "op": DOUBLE_X_OPERATION if is_double else COPY_X_OPERATION,
                        (DOUBLE_MARKER_FIELD if is_double else COPY_MARKER_FIELD): 1,
                        "unbound_flourishing_descriptor": copy.deepcopy(desc),
                        "stack": item.ref,
                    },
                )
            )
    trigger_batch.extend(
        storm_trigger_items(
            host,
            spell=item,
            card=card,
            program=program,
            prior_spell_count=prior_spell_count,
        )
    )
    collect_graveyard_cast_departure(host, card, graveyard_departure, trigger_batch)
    _dispatch_paid_zone_change_events(host, card, costs, trigger_batch)
    effective_spell = host._effective_card_data(card)
    cast_type_line = cast_event_type_line(
        getattr(host.state, CAST_EVENT_TYPE_SNAPSHOT_VERSION_FIELD, None), proposal.type_line, effective_spell,
    )
    cast_types, cast_subtypes, cast_supertypes = host._type_parts(cast_type_line)
    consume_temporary_play_timing(
        host.state.players[proposal.seat].stats, host.state.turn_sequence,
        type_line=cast_type_line, object_kind=card.object_kind,
    )
    from ..convoke_cast_triggers import committed_keywords

    cast_keywords = committed_keywords(host, proposal, card, program, item, effective_spell, cast_type_line)
    cast_colors = tuple(effective_spell.get("colors") or ())
    mana_cost = str(effective_spell.get("mana_cost") or "")
    has_x_cost = "{X}" in mana_cost.upper()
    from ..spell_cast_events import condition_mentions_first_x_cost_spell
    recorded_has_x_cost = (
        True
        if has_x_cost and any(
            condition_mentions_first_x_cost_spell(getattr(p, "event_condition", None))
            for p in host.semantics.programs_for_event("spell.cast")
        )
        else None
    )
    cast_mana_value = mana_value_of_cost(mana_cost, x_value=int(item.x_value or 0))
    host._record_turn_history(
        "spell_cast",
        actor=proposal.seat,
        object_incarnation=card.logical_object_id,
        types=cast_types,
        amount=cast_mana_value if getattr(host.state.turn_history, "spell_cast_value_history_version", None) == 1 else 0,
        origin=proposal.origin if getattr(host.state.turn_history,'spell_origin_history_version',None)==1 else None,
        spell_colors=(_colors(cast_colors)
                      if getattr(host.state.turn_history, "spell_color_history_version", None) == 1 else None),
        treasure_mana_spent=recorded_treasure_spent,
        has_x_cost=recorded_has_x_cost,
    )
    from ...spell_cast_names import record_spell_cast_names

    record_spell_cast_names(host, item=item, card=card, effective=effective_spell,
                            caster=proposal.seat, origin=proposal.origin, program=program)
    from ..x_cost_spell_history import X_COST_SPELL_NUMBER_CONTEXT, record_x_cost_spell_cast

    x_cost_spell_ordinal = record_x_cost_spell_cast(host.state, proposal.seat, mana_cost)
    from ...semantic_runtime.draw_library_03_runtime import record_peri_brown_historic_cast
    record_peri_brown_historic_cast(host.state, proposal.seat, cast_type_line)
    from ..first_face_down_cast_discount import record_face_down_creature_spell_cast
    record_face_down_creature_spell_cast(
        host.state,
        proposal.seat,
        cast_method=thaw_json(proposal.details).get("cast_method"),
        type_line=cast_type_line,
    )
    lifecycle = item.context.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if isinstance(lifecycle, Mapping) and lifecycle.get("kind") == FixedCastLifecycleKind.WARP.value:
        from ...turn_history import record_warped_spell

        record_warped_spell(host, actor=proposal.seat, object_incarnation=card.logical_object_id)
    card_fact = physical_card_event_context(host.state, card)
    from ...paired_kicker import PAIRED_KICKER_PAID_FIELD, PairedKickerPaid

    paid_pieces = item.context.get(PAIRED_KICKER_PAID_FIELD)
    paired_kicker = PairedKickerPaid.from_dict(paid_pieces) if paid_pieces is not None else None
    ordinary_fingerprint = (thaw_json(proposal.details)["selected_cost_option"].get("kicker_fingerprint")
                            if paired_kicker is None else None)
    from ..spell_cast_events import NO_COLORED_MANA_SPENT_FIELD
    no_colored = (
        True
        if not item.mana_colors_spent and any(
            getattr(p, "event", None) == "spell.cast"
            and isinstance(getattr(p, "event_condition", None), Mapping)
            and p.event_condition.get("field") == NO_COLORED_MANA_SPENT_FIELD
            for src in _ordered_event_sources(host, None)
            if src.zone == "battlefield" and not src.phased_out
            for p in host.semantics.programs_for_oracle(src.oracle_id)
        )
        else None
    )
    cast_event = SpellCastEvent(
        schema_version=10 if ordinary_fingerprint else 9 if paired_kicker is not None else 8 if card_fact else 7,
        kicker_fingerprint=ordinary_fingerprint,
        paired_kicker_paid=paired_kicker,
        card_ref=card.ref,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        controller=proposal.seat,
        origin=proposal.origin,
        stack_ref=item.ref,
        types=tuple(cast_types),
        subtypes=tuple(cast_subtypes),
        supertypes=tuple(cast_supertypes),
        colors=cast_colors,
        mana_value=cast_mana_value,
        owner=card.owner,
        active_player=host.state.active_player,
        caster_spell_number=prior_controller_spell_count + 1,
        kicked=card.annotations.get(KICKER_ANNOTATION) is True,
        has_x_cost="{X}" in mana_cost.upper(),
        has_adventure=getattr(host.card_record(card), "layout", None)
        == "adventure",
        keywords=cast_keywords,
        phase=host.state.phase,
        targets=tuple(item.targets),
        creature_target_controllers=cast_creature_target_controllers(host, item),
        mana_spent_total=item.context.get('mana_spent_total'),
        treasure_mana_spent=treasure_spent,
        no_colored_mana_spent=no_colored,
        **card_fact,
    )
    if program is not None and any(needs_own_main_phase_cast_fact(effect) for effect in program.effects):
        item.context[MAIN_PHASE_CAST_CONTEXT] = MainPhaseCastFact.from_event(cast_event).to_dict()
    from .mana_spend_entry import bind_paid_commander_entry, bind_paid_creature_entry
    from .mana_spend_triggers import spent_mana_cast_triggers

    bind_paid_commander_entry(host.state, item, card, mana_allocations)
    bind_paid_creature_entry(item, card, cast_event, mana_allocations)
    trigger_batch.extend(spent_mana_cast_triggers(host, cast_event, mana_allocations))
    context = cast_event.to_context()
    if x_cost_spell_ordinal is not None:
        context[X_COST_SPELL_NUMBER_CONTEXT] = x_cost_spell_ordinal
    event_sources = _ordered_event_sources(host,None)
    if all(source.object_id != card.object_id for source in event_sources):
        event_sources.append(card)
    trigger_batch = collect_trigger_items(
        host, "spell.cast", context, sources=event_sources, held_triggers=trigger_batch,
    )
    host._dispatch_semantic_event(
        "spell.cast_or_copy",
        context,
        sources=event_sources,
        trigger_batch=trigger_batch,
    )
    if "artifact" in cast_types:
        host._dispatch_semantic_event(
            "artifact.cast",
            context,
            sources=event_sources,
            trigger_batch=trigger_batch,
        )
    dispatch_legacy_paid_target_announcements(host, item, trigger_batch=trigger_batch)
    from ..crime import record_crime_for_stack_placement
    record_crime_for_stack_placement(host,item,trigger_batch=trigger_batch)
    from ...semantic_runtime.draw_library_reverse_river_runtime import river_songs_diary_imprint_trigger_items
    trigger_batch.extend(
        river_songs_diary_imprint_trigger_items(host, cast_event, spell_item=item)
    )
    from ...semantic_runtime.mana_casting_07_runtime import bill_potts_cast_trigger_items
    trigger_batch.extend(
        bill_potts_cast_trigger_items(host, cast_event, spell_item=item)
    )
    enqueue_trigger_batch(host, trigger_batch)


def _revalidate_fixed_lifecycle_contract(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    selected_option: Mapping[str, Any],
    *,
    x_value=None,
) -> None:
    from ..self_graveyard_discard import validate_self_graveyard_discard_option
    from ..death_cast_permissions import validate_qualified_death_option
    cast_view = prospective_cast_card(host, card, proposal.face)
    try:
        from .turn_cast_grants import revalidate_spell_grant

        revalidate_spell_grant(host, proposal, cast_view, selected_option)
    except (KeyError, TypeError, ValueError) as exc:
        reason = "stale_bestow_grant" if "bestow_fingerprint" in selected_option else "stale_turn_cast_grant"
        raise CastProposalError(str(exc), reason=reason) from exc
    try:
        from ..linked_death_cast import revalidate as revalidate_linked_death_cast
        revalidate_linked_death_cast(host, proposal.seat, cast_view, selected_option, origin=proposal.origin)
        revalidate_retrace_grant_use(host, proposal.seat, cast_view, selected_option, origin=proposal.origin)
        from ..graveyard_three_cast import revalidate as revalidate_three_other_grant
        revalidate_three_other_grant(host, proposal.seat, cast_view, selected_option, origin=proposal.origin)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason='stale_retrace_grant_contract') from exc
    try:
        validate_qualified_death_option(host, proposal.seat, cast_view, selected_option, origin=proposal.origin)
        validate_self_graveyard_discard_option(host, proposal.seat, cast_view, selected_option, origin=proposal.origin)
    except ValueError as exc:
        raise CastProposalError(str(exc),reason='stale_self_graveyard_discard_contract') from exc
    from ...cast_lifecycles import GRANTED_ESCAPE_USE_FIELD

    if GRANTED_ESCAPE_USE_FIELD in selected_option:
        from .escape_grants import validate_granted_escape_option

        try:
            if validate_granted_escape_option(
                host, proposal.seat, cast_view,
                selected_option, origin=proposal.origin, x_value=x_value,
            ):
                return
        except ValueError as exc:
            raise CastProposalError(str(exc), reason="stale_granted_escape_contract") from exc
    from ...semantic_runtime.draw_library_02_runtime import (
        LOCKER_ESCAPE_USE_FIELD,
        validate_locker_escape_option,
    )

    if LOCKER_ESCAPE_USE_FIELD in selected_option:
        try:
            if validate_locker_escape_option(
                host, proposal.seat, cast_view,
                selected_option, origin=proposal.origin,
            ):
                return
        except ValueError as exc:
            raise CastProposalError(str(exc), reason="stale_locker_escape_contract") from exc
    lifecycle_raw = selected_option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if lifecycle_raw is None:
        return
    try:
        proposed = FixedCastLifecycleSpec.from_dict(lifecycle_raw)
    except (FixedCastLifecycleError, TypeError) as exc:
        raise CastProposalError(
            str(exc),
            reason="stale_fixed_cast_lifecycle_contract",
        ) from exc
    card = cast_view
    if proposed.kind is FixedCastLifecycleKind.JUMP_START:
        from .lifecycle_costs import jump_start_result_allowed

        if not jump_start_result_allowed(host, proposal.seat, card):
            raise CastProposalError(
                "The proposed Jump-start spell is no longer eligible",
                reason="stale_fixed_cast_lifecycle_contract",
            )
    option_id = str(underlying_cast_cost_option_id(selected_option) or "")
    current = current_fixed_cast_lifecycle_spec(host, card, proposed.kind, option_id=option_id)
    expected_origin = {
        FixedCastLifecycleKind.AFTERMATH: "graveyard",
        FixedCastLifecycleKind.ESCAPE: "graveyard",
        FixedCastLifecycleKind.FORETELL: "exile",
        FixedCastLifecycleKind.JUMP_START: "graveyard",
        FixedCastLifecycleKind.MADNESS: "exile",
        FixedCastLifecycleKind.PLOT: "exile",
        FixedCastLifecycleKind.WARP: "hand",
        FixedCastLifecycleKind.RETRACE: "graveyard",
        FixedCastLifecycleKind.MAYHEM: "graveyard",
    }.get(proposed.kind)
    if proposed.kind is FixedCastLifecycleKind.AFTERMATH:valid_id=True
    elif proposed.kind is FixedCastLifecycleKind.RETRACE:valid_id=option_id=='retrace'
    elif proposed.kind is FixedCastLifecycleKind.FORETELL:
        valid_id = current == proposed
    elif hybrid_colors := proposed.hybrid_warp_colors():
        valid_id = option_id in {f"warp:{color}" for color in hybrid_colors}
    else:valid_id=option_id==proposed.kind.value
    if not valid_id and proposed.kind is FixedCastLifecycleKind.BUYBACK:
        from .global_alternatives import is_battlefield_optional_cost_option
        valid_id=is_battlefield_optional_cost_option(selected_option,proposed.kind.value)
    if (
        current != proposed
        or selected_option.get("fixed_cast_lifecycle_fingerprint")
        != proposed.fingerprint
        or (expected_origin is not None and proposal.origin != expected_origin)
        or not valid_id
        or (proposed.kind is FixedCastLifecycleKind.MAYHEM and not compiled_mayhem_permission(host, proposal.seat, card))
    ):
        raise CastProposalError(
            "The fixed cast-lifecycle contract changed before commit",
            reason="stale_fixed_cast_lifecycle_contract",
        )


def _extract_face_down_exile_quality_constraint(
    selected_option: Mapping[str, Any],
    details: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Parse and validate a closed CR 406.3b face-down exile quality constraint."""
    in_option = FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD in selected_option
    in_details = FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD in details
    raw_option = selected_option.get(FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD)
    raw_details = details.get(FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD)
    if in_option and in_details and raw_option != raw_details:
        raise CastProposalError(
            "Face-down exile quality constraint changed between option and announcement",
            reason="face_down_exile_quality_malformed",
        )
    raw = raw_option if in_option else raw_details
    if raw is None:
        return None
    if not isinstance(raw, Mapping) or not set(raw).issubset(_FACE_DOWN_EXILE_QUALITY_FIELDS):
        raise CastProposalError(
            "Face-down exile quality constraint is malformed",
            reason="face_down_exile_quality_malformed",
        )
    raw_types = raw.get("required_types_any", ())
    if not isinstance(raw_types, (list, tuple)) or any(
        type(entry) is not str or not entry.strip() or entry != entry.strip()
        for entry in raw_types
    ):
        raise CastProposalError(
            "Face-down exile quality types must be non-empty strings",
            reason="face_down_exile_quality_malformed",
        )
    min_mv = raw.get("min_mana_value")
    max_mv = raw.get("max_mana_value")
    if min_mv is not None and (type(min_mv) is not int or min_mv < 0):
        raise CastProposalError(
            "Face-down exile quality min_mana_value must be a non-negative integer",
            reason="face_down_exile_quality_malformed",
        )
    if max_mv is not None and (type(max_mv) is not int or max_mv < 0):
        raise CastProposalError(
            "Face-down exile quality max_mana_value must be a non-negative integer",
            reason="face_down_exile_quality_malformed",
        )
    if min_mv is not None and max_mv is not None and min_mv > max_mv:
        raise CastProposalError(
            "Face-down exile quality min_mana_value cannot exceed max_mana_value",
            reason="face_down_exile_quality_malformed",
        )
    return {
        "required_types_any": [entry.lower() for entry in raw_types],
        "min_mana_value": min_mv,
        "max_mana_value": max_mv,
    }


def _revalidate_face_down_exile_quality(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    details: Mapping[str, Any],
    selected_option: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Enforce CR 406.3b look permission and resulting-spell quality before revealing."""
    constraint = _extract_face_down_exile_quality_constraint(selected_option, details)
    if constraint is None:
        return None
    from ..exile_piles import ExilePileError, validate_quality_constrained_face_down_cast
    from ...morph import face_down_characteristics

    method_spec = _face_down_method_spec_from_details(details)

    def _resulting_spell_characteristics(exiled_card: Any) -> dict[str, Any]:
        if method_spec is not None:
            fd_chars = face_down_characteristics(method_spec.method)
            fd_types = sorted(str(t).lower() for t in fd_chars.get("card_types", ()))
            fd_mv = fd_chars.get("mana_value", 0)
            return {"types": fd_types, "mana_value": fd_mv}
        view = replace(prospective_cast_card(host, exiled_card, proposal.face), face_down=False)
        effective = host._effective_card_data(view)
        type_line = str(proposal.type_line or effective.get("type_line") or "")
        types, _, _ = host._type_parts(type_line)
        mana_cost = str(effective.get("mana_cost") or "")
        raw_x = details.get("x_value")
        x_val = raw_x if type(raw_x) is int and raw_x >= 0 else 0
        mv_raw = mana_value_of_cost(mana_cost, x_value=x_val)
        mv = int(mv_raw) if float(mv_raw).is_integer() else mv_raw
        return {"types": sorted(types), "mana_value": mv}

    try:
        result = validate_quality_constrained_face_down_cast(
            host.state,
            card,
            viewer=proposal.seat,
            required_types_any=constraint["required_types_any"],
            min_mana_value=constraint["min_mana_value"],
            max_mana_value=constraint["max_mana_value"],
            card_characteristics_getter=_resulting_spell_characteristics,
        )
    except ExilePileError as exc:
        raise CastProposalError(
            str(exc),
            status="unpayable",
            reason="face_down_exile_quality_invalid",
        ) from exc
    if not result.allowed:
        if result.reason == "unauthorized_face_down_viewer":
            raise CastProposalError(
                "Not authorized to look at or cast this face-down exiled card",
                status="unpayable",
                reason="face_down_exile_unauthorized_viewer",
            )
        raise CastProposalError(
            f"Resulting spell does not satisfy face-down exile cast quality constraint ({result.reason})",
            status="unpayable",
            reason=f"face_down_exile_{result.reason}",
        )
    return constraint


def _revalidate_cast_contracts(
    host: CastCommitHost,
    proposal: CastProposal,
    card: Any,
    record: Any,
    program: Any,
    details: Mapping[str, Any],
    response: Mapping[str, Any],
) -> dict[str, Any]:
    """Revalidate compiled casting contracts without mutating state."""

    cast_method = details.get("cast_method")
    proposed_method = _face_down_method_spec_from_details(details)
    if proposed_method is not None:
        if (
            compiled_fixed_mana_face_down_method_spec(
                host,
                card,
                method=cast_method,
            )
            != proposed_method
        ):
            raise CastProposalError(
                "The fixed-mana face-down contract changed before commit",
                reason=(
                    "stale_morph_contract"
                    if cast_method == MORPH_CAST_METHOD
                    else "stale_face_down_method_contract"
                ),
            )
    selected_option = dict(details["selected_cost_option"])
    _validate_random_leaf(selected_option)
    _revalidate_face_down_exile_quality(host, proposal, card, details, selected_option)
    from .beam_me_up import BeamMeUpError, validate_beam_me_up_proposal

    try:
        validate_beam_me_up_proposal(
            host,
            proposal.seat,
            card,
            selected_option,
            resulting_type_line=proposal.type_line,
        )
    except BeamMeUpError as exc:
        raise CastProposalError(str(exc), reason="stale_beam_me_up_contract") from exc
    if selected_option.get("kind") == "alternate":
        from ...disturb_model import MORE_THAN_MEETS_THE_EYE_COST_ID
        from .disturb_costs import cast_view_zone_permission, more_than_meets_the_eye_back_face

        view = prospective_cast_card(host, card, proposal.face)
        if (proposal.origin == "exile" and not details.get("during_resolution")
                and not cast_view_zone_permission(host, proposal.seat, view)):
            raise CastProposalError(
                "An alternative price does not grant permission to cast from exile",
                reason="stale_exile_cast_permission",
            )
        try:
            underlying = underlying_cast_cost_option_id(selected_option)
        except ValueError as exc:
            raise CastProposalError(str(exc), reason="stale_cast_declaration") from exc
        if (MORE_THAN_MEETS_THE_EYE_COST_ID in (proposal.cost_option_id, underlying)
                and more_than_meets_the_eye_back_face(host, view, proposal.face) is None):
            raise CastProposalError("Converted casting authority changed", reason="stale_converted_cast")
    if "fixed_public_alternative_cost" in selected_option:
        from .alternative_costs import validate_public_alternative

        try:
            validate_public_alternative(
                host, proposal.seat, prospective_cast_card(host, card, proposal.face), selected_option,
                committed_schema=getattr(program, "cost_schema", None), committing=True,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise CastProposalError(str(exc), reason="stale_public_alternative") from exc
    from .target_count_costs import validate_target_count_cost_commit
    try:validate_target_count_cost_commit(host,card,selected_option,proposal.targets)
    except ValueError as exc:raise CastProposalError(str(exc),reason='stale_target_count_cost') from exc
    from .kicked_targets import revalidate_kicked_target_contract
    revalidate_kicked_target_contract(host, program, selected_option)
    from .target_cardinality import validate_multikicker_target_commit
    try:
        validate_multikicker_target_commit(program, selected_option, proposal.targets, proposal=proposal, host=host)
    except (TypeError, ValueError) as exc:
        raise CastProposalError(str(exc), reason="stale_multikicker_targets") from exc
    from .gift_card_costs import validate_gift_commit
    try:
        validate_gift_commit(host, proposal.seat, program, selected_option, card=card)
    except (TypeError, ValueError) as exc:
        raise CastProposalError(str(exc), reason="stale_gift_option") from exc
    from .fixed_text_variant_costs import validate_text_variant_commit
    validate_text_variant_commit(host,card,program,selected_option)
    try:
        conspirators = conspire_tap_cards(host, proposal.seat, card, selected_option)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason='stale_conspire_contract') from exc
    if conspirators and tuple(c.ref for c in conspirators) != proposal.tap_cost_refs:
        raise CastProposalError('Conspire tap plan changed', reason='stale_conspire_contract')
    try:
        validate_multikicker_commit(host, card, selected_option)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason='stale_multikicker_contract') from exc
    try:
        validate_replicate_commit(host, card, selected_option, seat=proposal.seat, cast_type_line=proposal.type_line)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason='stale_replicate_contract') from exc
    try:
        validate_paid_entry_copy_commit(host, card, selected_option, seat=proposal.seat)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_paid_entry_copy_contract") from exc
    try:validate_kicker_commit(host,card,selected_option,announced_x=response.get("x"))
    except ValueError as exc:raise CastProposalError(str(exc),reason='stale_kicker_contract') from exc
    try:
        if not legal_flashback_result(selected_option, proposal.type_line):
            raise ValueError("Flashback requires a resulting instant or sorcery")
        validate_flashback_commit(
            host, proposal.seat, card, selected_option, origin=proposal.origin, face=proposal.face, x_value=response.get("x"),
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise CastProposalError(str(exc), reason="stale_flashback_contract") from exc
    from .harmonize_costs import validate_harmonize_cast

    try:
        validate_harmonize_cast(host, proposal, card, selected_option)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_harmonize_contract") from exc
    _revalidate_fixed_lifecycle_contract(
        host, proposal, card, selected_option,
        x_value=details.get("x_value"),
    )
    from .blitz import validate_granted_blitz_option

    try:
        validate_granted_blitz_option(
            host, proposal.seat, prospective_cast_card(host, card, proposal.face), selected_option,
            cast_type_line=proposal.type_line,
            x_value=details.get("x_value"),
        )
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_granted_blitz_contract") from exc
    evoke_payment = selected_option.get(EVOKE_PAYMENT_FIELD)
    if EVOKE_PAYMENT_FIELD in selected_option or "evoke_fingerprint" in selected_option:
        from ..ashling_the_limitless import (
            is_ashling_granted_evoke_option,
            validate_ashling_granted_evoke_option,
        )

        if is_ashling_granted_evoke_option(selected_option):
            from ...errors import GameRuleError

            # The sealed proposal carries the total after taxes, reductions and floors.
            # Only the alternate cost itself is fixed at four generic mana.
            total = selected_option.get("requirements")
            base = selected_option.get("base_requirements")
            if (not isinstance(total, Mapping) or total != thaw_json(proposal.requirements)
                    or any(type(n) is not int or n < 0 for n in total.values())
                    or not isinstance(base, Mapping) or set(base) != set(total)
                    or any(type(n) is not int or n < 0 for n in base.values())):
                raise CastProposalError("The granted Evoke price changed", reason="stale_evoke_contract")
            try:
                validate_ashling_granted_evoke_option(
                    host,
                    proposal.seat,
                    {**selected_option, "requirements": {k: v for k, v in base.items() if v}},
                    origin=proposal.origin,
                    type_line=proposal.type_line,
                )
            except GameRuleError as exc:
                raise CastProposalError(
                    str(exc),
                    reason="stale_evoke_contract",
                ) from exc
        else:
            if not validate_evoke_payment_marker(evoke_payment):
                raise CastProposalError(
                    "The Evoke payment marker is malformed",
                    reason="stale_evoke_contract",
                )
            evoke_fingerprint = selected_option.get("evoke_fingerprint")
            current = compiled_evoke_specs(host, record.oracle_id, spell_program=program)
            if (current or "evoke_fingerprint" in selected_option) and (
                len(current) != 1 or current[0].fingerprint != evoke_fingerprint
                or not any(price[EVOKE_PAYMENT_FIELD] == evoke_payment for price in current[0].cast_cost_options())
            ):
                raise CastProposalError(
                    "The Evoke contract changed before commit",
                    reason="stale_evoke_contract",
                )
    try:
        convoke_plan = revalidate_convoke_payment(
            host,
            proposal.seat,
            selected_option,
        )
    except ConvokeError as exc:
        raise CastProposalError(
            str(exc),
            status="unpayable",
            reason="stale_convoke_payment",
        ) from exc
    try:
        revalidate_delve_payment(host, proposal.seat, selected_option)
    except CastingPaymentKeywordError as exc:
        raise CastProposalError(
            str(exc),
            status="unpayable",
            reason="stale_delve_payment",
        ) from exc
    if convoke_plan is not None and tuple(convoke_plan.selected_refs) != tuple(
        ref for ref in proposal.tap_cost_refs if ref in convoke_plan.selected_refs
    ):
        raise CastProposalError(
            "The Convoke tap plan no longer matches the cast proposal",
            status="unpayable",
            reason="stale_convoke_payment",
        )
    from .additional_tap_costs import validate_fixed_tap_payment
    try:
        fixed_taps=validate_fixed_tap_payment(host,proposal.seat,card,selected_option)
        if not {c.ref for c in fixed_taps}<=set(proposal.tap_cost_refs):raise ValueError('Fixed tap reservation changed')
    except ValueError as exc:raise CastProposalError(str(exc),reason='stale_fixed_tap_cost') from exc
    from .waterbend_costs import validate_cast_waterbend
    try:
        waterbend_cards=validate_cast_waterbend(host,proposal.seat,card,selected_option)
        if not {c.ref for c in waterbend_cards}<=set(proposal.tap_cost_refs):raise ValueError('Waterbend reservation changed')
    except ValueError as exc:raise CastProposalError(str(exc),reason='stale_waterbend_cost') from exc
    from ..tap_creatures_flash_cost import validate_tap_permanents_flash_payment
    try:
        tap_flash_cards = validate_tap_permanents_flash_payment(host, proposal.seat, card, selected_option)
        if any(c.ref in proposal.tap_cost_refs for c in tap_flash_cards):
            raise ValueError('Tap-flash permanent overlaps another tap cost')
    except ValueError as exc:
        raise CastProposalError(str(exc), reason='stale_tap_flash_cost') from exc
    return selected_option


def commit_cast(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
) -> None:
    from ...conditional_exile_return import commit_cast_with_conditional_returns
    commit_cast_with_conditional_returns(host,proposal,response)


@dataclass(frozen=True)
class _PlacedSpell:
    item: StackItem
    incarnation: str
    stack_id: str

    declaration: str
    # Private, transaction-local. Includes provider identity and selected method
    # even when two grants share the same visible price and stack context.
    payment: str | None = None

    @staticmethod
    def payment_key(option, response):
        from ...util import stable_json

        return stable_json([option, dict(response)])


    @staticmethod
    def capture(item):
        from ...util import stable_json
        from ...announced_damage import ANNOUNCED_DAMAGE_CONTEXT
        from ..cast_cascade_grants import _CAST_CASCADE_BINDING
        from ..next_cast_counter_protection import _ANNOUNCED_PROTECTION_FIELD

        context = getattr(item, "context", {})
        from ...death_cast_permission_model import DEATH_CAST_CHOICE_FIELD
        from .spell_text import CAST_TEXT_FRAMES

        fields = _StackPayment.choice_fields() + (DEATH_CAST_CHOICE_FIELD, CAST_TEXT_FRAMES,
                  "next_spell_payment_grants", "granted_improvise", "cant_be_countered",
                  "cast_method", "cast_option_effects", "aura_spell",
                  "aura_enchant_spec", "targets_chosen_at_creation", "targets_revalidated",
                  "target_groups", "target_snapshots", "target_schema_override",
                  "cast_origin", ANNOUNCED_DAMAGE_CONTEXT,
                  FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD,
                  _CAST_CASCADE_BINDING, _ANNOUNCED_PROTECTION_FIELD)
        return stable_json([item.controller, item.semantic_key, item.chosen_face,
                            getattr(item, "default_destination", None),
                            getattr(item, "visibility", None),
                            item.targets, item.modes, item.x_value, getattr(item, "y_value", None),
                            getattr(item, "ref", None), getattr(item, "kind", None),
                            {key: context[key] for key in fields if key in context}])

    def validate(self, host, card, option=None, response=None):
        if self.payment is not None and (
            response is None or self.payment_key(option, response) != self.payment
        ):
            raise CastProposalError("Changed announced price or provider", reason="stale_cast_declaration")
        # Payment can remove the permission provider, never replace the spell.
        if (host.state.cards.get(card.object_id) is not card or card.zone != "stack"
                or getattr(card, "active_face", self.item.chosen_face) != self.item.chosen_face
                or card.logical_object_id != self.incarnation
                or self.capture(self.item) != self.declaration
                or self.item.stack_id != self.stack_id or self.item.card_object_id != card.object_id
                or [entry is self.item for entry in host.state.stack
                    if entry.stack_id == self.stack_id
                    or (getattr(entry, "kind", None) == "spell"
                        and getattr(entry, "card_object_id", None) == card.object_id)] != [True]):
            raise CastProposalError("Announced spell changed during payment", reason="stale_cast_declaration")


@dataclass(frozen=True)
class _StackPayment:
    """Historical costs survive later casts. Targets and stack order may change."""

    item: StackItem
    receipt: str
    stack_id: str | None

    @staticmethod
    def choice_fields():
        from ...paired_kicker import PAIRED_KICKER_PAID_FIELD
        from .multikicker_costs import MULTIKICKER_FIELD
        from .replicate_costs import REPLICATE_FIELD

        from .casualty_costs import CASUALTY_FIELD
        from .conspire_costs import CONSPIRE_FIELD
        from .gift_card_costs import GIFT_CARD_PROMISE_FIELD
        from .paid_entry_copy_costs import PAID_ENTRY_COPY_FIELD
        from ...declared_cast_cost_model import DECLARED_CAST_COSTS_FIELD
        from ...evoke import EVOKE_PAYMENT_FIELD
        from ...mutate_model import MUTATE_PAYMENT_FIELD

        return (
                  CASUALTY_FIELD, CONSPIRE_FIELD, GIFT_CARD_PROMISE_FIELD,
                  PAID_ENTRY_COPY_FIELD, DECLARED_CAST_COSTS_FIELD,
                  EVOKE_PAYMENT_FIELD, MUTATE_PAYMENT_FIELD,
                  PAIRED_KICKER_PAID_FIELD, MULTIKICKER_FIELD, REPLICATE_FIELD, "was_foretold",
                "cost_option", "kicked")

    @staticmethod
    def key(item):
        from ...util import stable_json

        counts = getattr(item, "mana_spent_counts", None)
        context = getattr(item, "context", {})
        # Serialize by value before dispatch. Rebuilt entries may still share
        # the original activation's nested payment snapshots.
        fields = _StackPayment.choice_fields() + (
            "mana_spent_total", "cost_objects", "cost_object_snapshots", "cost_mana_value_plus_one",
        )
        return stable_json([
            getattr(item, "x_value", None),
            getattr(item, "mana_colors_spent", ()),
            None if counts is None else counts.to_dict(),
            {key: context[key] for key in fields if key in context},
        ])

    @classmethod
    def capture(cls, item):
        return cls(item, cls.key(item), getattr(item, "stack_id", None))

    @classmethod
    def history(cls, stack):
        return tuple(cls.capture(entry) for entry in stack)

    @staticmethod
    def validate_stack(stack, prior, current):
        # Dispatch may rebuild entries or reorder the stack. Compare payment
        # by stack identity, including any rebuilt object still in play.
        live = {}
        for entry in stack:
            if entry.stack_id in live:
                raise CastProposalError("Duplicate stack identity", reason="stale_cast_declaration")
            live[entry.stack_id] = entry
        for payment in (*prior, current):
            payment.validate()
            entry = live.get(payment.stack_id)
            if entry is None:
                if payment is current:
                    raise CastProposalError("Missing cast spell", reason="stale_cast_declaration")
                continue
            if entry is not payment.item and payment.key(entry) != payment.receipt:
                raise CastProposalError("Changed payment on stack", reason="stale_cast_declaration")

    def validate(self):
        if getattr(self.item, "stack_id", None) != self.stack_id or self.key(self.item) != self.receipt:
            raise CastProposalError("Changed payment on stack", reason="stale_cast_declaration")


def _reveal_cast_source(host, card, details):
    if card.zone == "exile" and card.object_kind == "card" and card.face_down and _face_down_method_spec_from_details(details) is None:
        from ...zone_object_state import reveal_exiled_card

        reveal_exiled_card(card, viewers=host.seats)


def _prepare_cast_announcement(host, proposal, card, record, program, selected_option, details, response, *, foretell_context=None):
    """Place the initial spell and attach pre-payment characteristics before observers run."""
    from ...cast_source_placement_model import cast_source_placement_version
    from .spell_context import PendingNextSpellReservation
    prepared_item=None
    if cast_source_placement_version(getattr(host.state,'cast_source_placement_version',None))==1:
        payment = _PlacedSpell.payment_key(selected_option, response)
        _reveal_cast_source(host, card, details)
        prepared_item=_create_spell_item(host,proposal,card,record,program,selected_option,details,{},
            _AdditionalCostCommit([],[],{},{},[],[]),preparing=True)
        from ...semantic_runtime.battlefield_cascade_grants import CASCADE_GRANT_EVENT, CAST_ANNOUNCEMENT_MARKER
        if host.semantics.programs_for_event(CASCADE_GRANT_EVENT):
            prepared_item.context[CAST_ANNOUNCEMENT_MARKER] = True
    try:
        grants = AnnouncedCastGrants.reserve(host, proposal)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_announced_cast_grant") from exc
    if prepared_item is not None:
        prepared_item.context.update(grants.context())
        prepared_item.context.update(foretell_context or {})
        host.state.stack.append(prepared_item)
        pending_effects = PendingNextSpellReservation.reserve(host, proposal, card, type_line=proposal.type_line)
        from ...next_spell_costs import attach_reserved_spell_grants
        attach_reserved_spell_grants(pending_effects, host, proposal, card, consume=False)
        placement = _PlacedSpell(prepared_item, card.logical_object_id, prepared_item.stack_id,
                                 _PlacedSpell.capture(prepared_item), payment)
        observe_cast_source_placement(host, prepared_item)
        placement.validate(host, card, selected_option, response)
        return placement, grants, pending_effects
    return None, grants, PendingNextSpellReservation()


def _finish_cast_event_dispatch(
    host, proposal, card, item, program, costs, *, prior_spell_count,
    prior_controller_spell_count, payment_triggers, mana_allocations, graveyard_departure,
):
    from .spell_context import capture_cast_locked_amount
    from ...rules.snow_mana_search_life import capture as capture_snow_search_life

    capture_cast_locked_amount(host, program, item, card)
    capture_snow_search_life(host, program, item, card, mana_allocations)
    _dispatch_cast_events(
        host, proposal, card, item, program, costs,
        prior_spell_count=prior_spell_count,
        prior_controller_spell_count=prior_controller_spell_count,
        payment_triggers=payment_triggers, mana_allocations=mana_allocations, graveyard_departure=graveyard_departure,
    )
    collect_legacy_paid_ward_occurrences(host, item)
    host.state.players[proposal.seat].yield_policy = YieldPolicy()


def _commit_cast_mana(
    host, proposal, card, response, selected_option, requirements, spend_context,
    excluded, spliced_cards, assist, blight_payment,
):
    from .assist_payment import apply_assist_cast_mana, commit_assist_cast_payment
    from .spell_mana_payments import capture_spell_mana_payment

    if assist is not None:
        apply_assist_cast_mana(host, assist, proposal, card, response, spend_context=spend_context,
                               excluded=excluded, spliced_cards=spliced_cards)
        spent, activations, payment_triggers, mana_allocations = commit_assist_cast_payment(
            host, assist, response, requirements, spend_context,
        )
    else:
        mana_response, mana_replay = blight_cast_mana_response(blight_payment, response)
        payer_protection = {"preserve_source_id": blight_payment.payer_id} if blight_payment is not None else {}
        from ...mana_followup import selected_zone_cost_refs
        with blight_cast_replacement_scope(blight_payment):
            mana_payment = host._pay_for_cost(
                proposal.seat, requirements, mana_response, exclude_sources=excluded,
                spend_context=spend_context, unavailable_for_reply=selected_zone_cost_refs(selected_option),
                **payer_protection, **cast_snow_payment_kwargs(selected_option),
            )
        if mana_replay is not None:
            mana_replay.validate()
        spent, activations = mana_payment.spent, mana_payment.activations
        mana_allocations = (mana_payment.allocation,)
        payment_triggers = capture_spell_mana_payment(host, player=proposal.seat, paid=mana_payment.allocation)
    return spent, activations, payment_triggers, mana_allocations


def _revalidate_cast_announcement(
    host: CastCommitHost, proposal: CastProposal, response: Mapping[str, Any],
):
    from .proposal import validate_cast_commit_x
    from .source_placement import revalidate_cast_source

    validate_cast_commit_x(proposal, response, state=host.state)
    details = dict(thaw_json(proposal.details))
    selected = details.get("selected_cost_option")
    if isinstance(selected, Mapping) and selected.get("id") != proposal.cost_option_id:
        # Legacy casts lack the strict declaration seal. A coordinated ID and
        # mask swap can still be internally valid for a different printed cost.
        from ...paired_kicker import PairedKickerPaid
        if (PairedKickerPaid._selections(selected)
                or PairedKickerPaid._selections({"id": proposal.cost_option_id})):
            raise CastProposalError("Changed paired Kicker choice", reason="stale_cast_declaration")
    card, record, program = revalidate_cast_source(host, proposal, details, response)
    from ..prototype import revalidate_prototype_cast
    try:revalidate_prototype_cast(host,card,details)
    except ValueError as exc:raise CastProposalError(str(exc),reason='stale_prototype_contract') from exc
    from ..fuse import revalidate_fuse_cast
    try:revalidate_fuse_cast(host,card,details)
    except ValueError as exc:raise CastProposalError(str(exc),reason='stale_fuse_contract') from exc
    # Keep one transaction-local value for lifecycle checks and both stack
    # constructors. A zero supplied by a free target price is not omission.
    if isinstance(selected, Mapping):
        details["x_value"] = selected.get("announced_target_x",
            selected.get("announced_additional_x", response.get("x")))
    selected_option = _revalidate_cast_contracts(
        host,
        proposal,
        card,
        record,
        program,
        details,
        response,
    )
    from ...announced_damage import revalidate_cast_allocation
    schema = details.get("target_schema_override")
    revalidate_cast_allocation(
        schema if schema is not None else getattr(program, "target_schema", None),
        proposal.targets, details, response,
    )
    from ..action_proposals import CastProposal as ValidatedCast, freeze_json
    if isinstance(proposal, ValidatedCast):
        from dataclasses import replace
        original = thaw_json(proposal.details)
        fingerprint = original.pop("announcement_fingerprint", None)
        if fingerprint != replace(proposal, details=freeze_json(original)).fingerprint:
            raise CastProposalError("Changed casting choices", reason="stale_cast_declaration")
    from ...mana_payment_continuations import bind_cast_payment_option
    bind_cast_payment_option(host, selected_option)
    return card, record, program, details, selected_option


def _commit_cast_costs_and_stack(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
) -> bool:
    """Commit one revalidated cast proposal through authoritative owners."""
    with process_draw_hold_scope(host, process_kind="cast", process_id=f"cast:{proposal.fingerprint}"):
        return _commit_cast_costs_and_stack_body(host, proposal, response)


def _commit_cast_costs_and_stack_body(
    host: CastCommitHost,
    proposal: CastProposal,
    response: Mapping[str, Any],
) -> bool:
    """Execute cast payment, cost, stack placement, and completion under CR 121.8."""

    prior_payments = _StackPayment.history(host.state.stack)
    card, record, program, details, selected_option = _revalidate_cast_announcement(host, proposal, response)
    shared_play = reserve_exile_play(host, proposal, card, selected_option)
    action_window = ActionWindow.capture(
        host.state, proposal.seat, during_resolution=bool(details.get("during_resolution")),
    )
    requirements = dict(thaw_json(proposal.requirements))
    tap_cards = [
        host._resolve_object(
            proposal.seat,
            ref,
            zones={"battlefield"},
            controlled_only=True,
        )
        for ref in proposal.tap_cost_refs
    ]
    from .assist_payment import prepare_assist_cast
    assist = prepare_assist_cast(host, proposal, card, selected_option, response)
    if 'waterbend_payment' in selected_option:
        from ..waterbend_payments import bind_waterbend_response
        bind_waterbend_response(response,selected_option['waterbend_payment'])
    from .global_alternatives import reserve_turn_limited_battlefield_cost
    try:
        reserve_turn_limited_battlefield_cost(host, proposal, card, selected_option, cast_method=details.get("cast_method"))
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_battlefield_alternative_cost") from exc
    from .spell_mana_payments import spell_payment_colors
    from ...opponent_library_exile import commit_opponent_library_exile_spend_context
    spend_context = commit_opponent_library_exile_spend_context(
        host, proposal, card, selected_option, details, TYPED_MANA_SPEND_TYPE_LINE_FIELD,
    )
    graveyard_departure = capture_graveyard_cast_departure(host, card)
    from .lifecycle_costs import foretold_stack_context
    foretell_context = foretold_stack_context(card)
    payment_origin = card.zone
    placement, grants, pending_effects = _prepare_cast_announcement(
        host, proposal, card, record, program, selected_option, details, response,
        foretell_context=foretell_context,
    )
    prepared_item = placement.item if placement is not None else None
    if placement is None:
        _reveal_cast_source(host, card, details)
        legacy_payment = _PlacedSpell.payment_key(selected_option, response)
        legacy_source = (card.object_id, card.logical_object_id, card.ref, card.zone)

    def validate_payment():
        if placement is not None:
            placement.validate(host, card, selected_option, response)
        elif (host.state.cards.get(card.object_id) is not card
              or legacy_source != (card.object_id, card.logical_object_id, card.ref, card.zone)
              or _PlacedSpell.payment_key(selected_option, response) != legacy_payment):
            raise CastProposalError("Changed source or declaration during payment", reason="stale_cast_declaration")

    spend_context = spell_payment_colors(host, proposal.seat, card, spend_context, option=selected_option, origin=payment_origin)
    from .splice_costs import announce_splice_sources
    spliced_cards = announce_splice_sources(host, proposal, card, selected_option)
    from ..tap_creatures_flash_cost import (
        commit_tap_permanents_flash_payment,
        validate_tap_permanents_flash_payment,
    )
    try:
        tap_flash_cards = validate_tap_permanents_flash_payment(host, proposal.seat, card, selected_option)
        if any(c.ref in proposal.tap_cost_refs for c in tap_flash_cards):
            raise ValueError('Tap-flash permanent overlaps another tap cost')
    except ValueError as exc:
        raise CastProposalError(str(exc), status="unpayable", reason="stale_tap_flash_cost") from exc
    excluded = (
        {
            card.object_id,
            *(payment_card.object_id for payment_card in tap_cards),
            *(flash_card.object_id for flash_card in tap_flash_cards),
        }
        | hand_credit_reserved_ids(selected_option)
    )
    blight_payment = prepare_blight_cast_payment(host, proposal, selected_option, response)
    prior_next_spell_uncounterable = bool(
        host.state.players[proposal.seat].stats.get("next_spell_uncounterable", False)
    )
    spent, activations, payment_triggers, mana_allocations = _commit_cast_mana(
        host, proposal, card, response, selected_option, requirements, spend_context,
        excluded, spliced_cards, assist, blight_payment,
    )
    paid_next_spell_uncounterable = (
        not prior_next_spell_uncounterable
        and bool(host.state.players[proposal.seat].stats.get("next_spell_uncounterable", False))
    )
    validate_payment()
    from .post_mana_checks import revalidate_resources_after_mana
    revalidate_resources_after_mana(host, proposal, card, selected_option, details)
    from ..convoked_connive import committed_convoker_context

    committed_taps = _commit_tap_costs(host, proposal, card)
    try:
        commit_tap_permanents_flash_payment(
            host,
            proposal.seat,
            card,
            selected_option,
            cost_option_id=proposal.cost_option_id,
        )
    except ValueError as exc:
        raise CastProposalError(str(exc), status="unpayable", reason="stale_tap_flash_cost") from exc
    convoked_connive_context = committed_convoker_context(host, program, selected_option, committed_taps, proposal.seat)
    _pay_cast_choice_life_costs(host, proposal, card, selected_option)
    validate_payment()
    with blight_cast_replacement_scope(blight_payment):
        costs = _commit_additional_costs(
            host, proposal, response, card, selected_option, program=program, blight_payment=blight_payment,
        )
    from .beam_me_up import (
        BEAM_ME_UP_GRANT_SOURCE_FIELD,
        BEAM_ME_UP_PAYMENT_FIELD,
        BeamMeUpError,
        commit_beam_me_up_return,
        is_beam_me_up_option,
    )

    if is_beam_me_up_option(selected_option):
        try:
            payment = selected_option.get(BEAM_ME_UP_PAYMENT_FIELD)
            grant_source = selected_option.get(BEAM_ME_UP_GRANT_SOURCE_FIELD)
            if not isinstance(payment, Mapping):
                raise BeamMeUpError("Beam me up return payment receipt is malformed")
            creature = host.state.cards.get(payment.get("object_id"))
            if (
                creature is None
                or creature.ref != payment.get("object_ref")
                or creature.logical_object_id != payment.get("logical_object_id")
            ):
                raise BeamMeUpError("Beam me up creature changed before commit")
            commit_beam_me_up_return(
                host,
                proposal.seat,
                creature,
                grant_source=grant_source,
            )
        except BeamMeUpError as exc:
            raise CastProposalError(str(exc), reason="stale_beam_me_up_contract") from exc
    validate_payment()
    item = _create_spell_item(
        host,
        proposal,
        card,
        record,
        program,
        selected_option,
        details,
        spent,
        costs,
        existing_item=prepared_item,
    )
    item.context.update(grants.context())
    item.context.update(foretell_context)
    if prepared_item is not None:
        declaration_matches = placement.capture(item) == placement.declaration
        paid_protection_granted = False
        if (not declaration_matches and paid_next_spell_uncounterable
                and item.context.get("cant_be_countered") is True
                and not prepared_item.context.get("cant_be_countered")):
            # Restricted mana (CR 601.2h) can grant counter protection after placement.
            previous_context = item.context
            restored = dict(previous_context)
            if "cant_be_countered" in prepared_item.context:
                restored["cant_be_countered"] = prepared_item.context["cant_be_countered"]
            else:
                restored.pop("cant_be_countered", None)
            item.context = restored
            try:
                declaration_matches = placement.capture(item) == placement.declaration
                paid_protection_granted = declaration_matches
            finally:
                item.context = previous_context
        if not declaration_matches:
            raise CastProposalError("Changed finalized spell declaration", reason="stale_cast_declaration")
        prepared_item.mana_colors_spent=item.mana_colors_spent
        prepared_item.mana_spent_counts=item.mana_spent_counts
        prepared_item.context=item.context
        if paid_protection_granted:
            placement = _PlacedSpell(
                prepared_item, placement.incarnation, placement.stack_id,
                placement.capture(prepared_item), placement.payment,
            )
        item=prepared_item
    item.context.update(convoked_connive_context)
    # Legacy replay places the spell only after payment. From here both
    # versions must preserve the same announcement through rider attachment.
    finalized = placement or _PlacedSpell(
        item, card.logical_object_id, item.stack_id, _PlacedSpell.capture(item), legacy_payment,
    )
    current_payment = _StackPayment.capture(item)
    commit_reveal_additional_costs(host,proposal,card,item,selected_option)
    if costs.beheld_linked_exile is not None:
        from ...beheld_exile_state import bind_paid_beheld_exile

        bind_paid_beheld_exile(item, card, costs.beheld_linked_exile)
    if costs.delve_linked_exile:
        from ..attack_return_linked_exile import bind_paid_delve_exile

        bind_paid_delve_exile(item, card, costs.delve_linked_exile)
    from ..etb_counter_on_convoke_payers import bind_paid_convoke_payers
    bind_paid_convoke_payers(host, item, card, selected_option, committed_taps, proposal.seat)
    from .behold_costs import commit_behold_additional_costs
    beheld = commit_behold_additional_costs(host, proposal, card, item, selected_option)
    if beheld is not None:
        item.context[BEHOLD_COST_INFORMATION_FIELD] = beheld
    if placement is not None:
        placement.validate(host, card, selected_option, response)
    try:
        grants.commit(host, proposal)
        if prepared_item is not None:
            pending_effects.consume(host, proposal)
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="stale_announced_cast_grant") from exc
    item.notes = str(response.get("note") or "")
    prior_spell_count = prior_storm_spell_count(host)
    prior_controller_spell_count = _prior_controller_spell_count(
        host,
        proposal.seat,
    )
    if prepared_item is None:
        host.state.stack.append(item)
        from .spell_context import PendingNextSpellReservation
        from ...next_spell_costs import attach_reserved_spell_grants
        reserved = PendingNextSpellReservation.reserve(host, proposal, card, type_line=proposal.type_line)
        attach_reserved_spell_grants(reserved, host, proposal, card, consume=True)
    commit_cast_permissions(host, item, card, proposal, selected_option)
    if 'waterbend_payment' in selected_option:
        from ...waterbend import WaterbendPayment
        from ..waterbend_payments import dispatch_waterbend_occurrence
        dispatch_waterbend_occurrence(host,proposal.seat,WaterbendPayment.from_dict(selected_option['waterbend_payment']),source_ref=card.ref,reason='Waterbend casting cost')
    if proposal.origin == "command" and card.is_commander:
        from ...commander import CommanderIdentityError, casting_commander
        from ...commander_cast_counts import record_commander_cast
        if casting_commander(host.state, item) is not card:
            raise CommanderIdentityError("Commander cast lost its physical spell")
        record_commander_cast(host.state, proposal.seat, card)
    _validate_cast_targets(item, proposal)
    _record_cast(
        host, proposal, card, item, spent, activations, selected_option, costs,
        # Keep the legacy post-payment placement event unchanged.
        action_window=action_window if placement is not None else None,
    )
    finalized.validate(host, card, selected_option, response)
    commit_turn_cast_grant_use(host,selected_option,spell=card,caster=proposal.seat)
    commit_graveyard_cast_grants(host, proposal, card, selected_option)
    finalized.validate(host, card, selected_option, response)
    current_payment.validate()
    if shared_play is not None:
        shared_play.commit(host)
    _finish_cast_event_dispatch(
        host, proposal, card, item, program, costs, prior_spell_count=prior_spell_count,
        prior_controller_spell_count=prior_controller_spell_count,
        payment_triggers=payment_triggers, mana_allocations=mana_allocations, graveyard_departure=graveyard_departure,
    )
    _StackPayment.validate_stack(host.state.stack, prior_payments, current_payment)
    return bool(details.get('during_resolution'))


__all__ = [
    "active_process_draw_hold",
    "can_pay_cost_with_process_draw",
    "CastCommitHost",
    "commit_cast",
    "FACE_DOWN_EXILE_QUALITY_CONSTRAINT_FIELD",
    "held_draw_characteristics",
    "hold_drawn_card_for_active_process",
    "is_card_held_face_down_by_process",
    "PROCESS_DRAW_HOLD_ANNOTATION",
    "process_draw_hold_scope",
    "project_process_draw_for_viewer",
    "queue_deferred_process_draw_event",
]
