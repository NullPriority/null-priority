from __future__ import annotations

from ..announced_energy_reanimation import activation_energy_payment
from .transform_snapshot import activation_transform_context

from collections.abc import Mapping, Sequence
import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from ...cost_payments import ManaCostPayment

from ...abilities import ActivatedAbility
from .query import activation_source_allowed
from ...characteristic_read_frames import characteristic_read_frame, characteristic_read_method
from ...activation_mana_cost import (
    ActivationManaCostOption,
)
from .pricing import select_activation_mana_option
from ...attachment_references import (
    SourceAttachmentSnapshot,
    capture_source_attachment_snapshot,
    required_attachment_relation,
)
from ...counter_state import (
    CounterChange,
    commit_counter_changes,
    plan_counter_changes,
    ticket_debit,
)
from ...counter_placement import (
    commit_prepared_counter_placements,
    CounterPlacementError,
    CounterPlacementRequest,
    prepare_counter_placements,
)
from ...activation_x import announced_artifact_tap_choice
from ...errors import GameRuleError
from ...crew import CrewAbilityError, pay_crew_cost
from ...mana_activation import complete_mana_activation
from ..creature_ability_activation import capture_creature_ability_activation, publish_creature_ability_activation
from ..chosen_color_draw_price import draw_spend_context
from ..hand_artifact_mana import artifact_hand_selection_for_commit
from ...mana_restrictions import (
    ability_has_c_if_relevant, ability_has_x_if_relevant, ability_mana_spend_context,
    ability_source_colors_if_relevant,
)
from ...mana_undo import clear_mana_undo_stack
from ...model import StackItem, YieldPolicy
from ...control_effects import capture_control_duration
from ...replacement.immutable import thaw_value
from ...zone_trigger_events import ZoneTransitionKind
from ...station import (
    STATION_CONTEXT_KEY,
    StationAbilityError,
    pay_station_cost,
    station_cost_choice,
)
from ...tap_state import set_permanent_tapped
from ..activation_costs import (
    FixedTapActivationCostError,
    pay_fixed_tap_cost,
    fixed_combat_return_cost_context,
)
from ...combat_entry_activations import (
    begin_ninjutsu_reveal,
    FIXED_COMBAT_RETURN_CONTEXT,
    NINJUTSU_ACTIVATED_EVENT,
    ENCORE_EFFECT_OPERATION,
    ENCORE_COPY_IDENTITY_FIELD,
    ENCORE_COPY_IDENTITY_CONTEXT,
)
from ...trigger_processing import collect_ward_occurrences
from ...trigger_processing import enqueue_trigger_batch
from ...cycling_abilities import CYCLING_MECHANIC_ID, CyclingActivation
from ..action_proposals import ActivationProposal, thaw_json
from .model import ActivationProposalError
from .conditions import activation_condition_status
from .equip_permissions import (
    EQUIP_PAYMENT_FIELD, record_committed_equip_activation, selected_equip_price,
)
from .counter_costs import (
    commit_source_counter_removal_cost,
    SourceCounterActivationCostError,
)


class ActivationCommitHost(Protocol):
    state: Any
    seats: list[str]
    semantics: Any

    def _resolve_object(self, actor: str, ref: str, *, zones: set[str], **kwargs: Any) -> Any: ...

    def _activated_abilities(self, source: Any) -> tuple[ActivatedAbility, ...]: ...

    def _crew_threshold(self, ability: ActivatedAbility) -> int | None: ...

    def _pay_crew_cost(
        self,
        seat: str,
        source: Any,
        ability: ActivatedAbility,
        response: Mapping[str, Any],
    ) -> tuple[list[str], Mapping[str, Any]]: ...

    def _pay_ability_choice_costs(
        self,
        seat: str,
        source: Any,
        ability: ActivatedAbility,
        response: Mapping[str, Any],
    ) -> list[str]: ...

    def _target_snapshot(self, ref: str) -> Mapping[str, Any]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _copyable_characteristics(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]: ...

    def _pay_for_cost(self, seat: str, requirements: Mapping[str, int], response: Mapping[str, Any], **kwargs: Any) -> ManaCostPayment: ...

    def move_card(self, object_id: str, zone: str, **kwargs: Any) -> Any: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def display_name(self, object_id: str) -> str: ...

    def _log(self, actor: str | None, code: str, summary: str, details: Any = None, **kwargs: Any) -> None: ...

    def _stabilize(self) -> bool: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> Sequence[Any]: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        **kwargs: Any,
    ) -> list[str]: ...


@characteristic_read_method
def _recheck_waterbend(host, seat, source, ability, requirements, receipt):
    from ...waterbend import WaterbendPayment
    from ..waterbend_payments import activation_waterbend_plan

    payment = WaterbendPayment.from_dict(receipt)
    plan = activation_waterbend_plan(
        host, seat, source, ability, requirements,
        {"waterbend_cards": [obj.ref for obj in payment.objects], "_waterbend_payment": receipt},
        hint=False,
    )
    if plan is None:
        raise ValueError("Waterbend can no longer pay the quoted activation cost")
    return plan[0]


def _revalidate_activation_authority(host, proposal, source, ability):
    """Check current activation permission and conditions before the timing window."""
    from .query import activation_actor_allowed

    if not activation_actor_allowed(host, proposal.seat, source, ability):
        if ability.activation_grantor is not None:
            raise ActivationProposalError("Only the original grantor may activate this ability", reason="wrong_grantor")
        if ability.tap_source or ability.untap_source:
            raise ActivationProposalError("The source activation permission changed", reason="stale_source")
        raise ActivationProposalError("Activation permission changed", reason="stale_activation_authority")
    condition_status, condition_reason = activation_condition_status(
        host,
        proposal.seat,
        ability,
        source,
    )
    if condition_status != "payable":
        raise ActivationProposalError(
            "The activation condition changed after proposal construction",
            status=(
                "unresolved"
                if condition_status == "unresolved"
                else "unpayable"
            ),
            reason=condition_reason or "stale_activation_condition",
        )


def _revalidate_activation(
    host: ActivationCommitHost, proposal: ActivationProposal
) -> tuple[Any, ActivatedAbility, ActivationManaCostOption | None, ActivatedAbility]:
    source = host._resolve_object(
        proposal.seat,
        proposal.source_ref,
        zones={proposal.source_zone},
        controlled_only=False,
        owned_only=False,
    )
    if source.object_id != proposal.source_object_id:
        raise ActivationProposalError(
            "The activation source changed after proposal construction",
            reason="stale_source",
        )
    from .proposal import unique_activation_instance, validate_activation_price, validate_activation_window

    ability = unique_activation_instance(
        (a for a in host._activated_abilities(source) if activation_source_allowed(host, source, a)),
        proposal.ability_id,
    )
    if ability is None:
        raise ActivationProposalError(
            "The selected ability is no longer available",
            reason="stale_ability",
        )
    validate_activation_price(source, ability)
    _revalidate_activation_authority(host, proposal, source, ability)
    validate_activation_window(host, proposal.seat, source, ability)
    details = thaw_json(proposal.details)
    if ability.loyalty_delta is not None:
        from .cost_modifiers import loyalty_quote
        current = loyalty_quote(host, proposal.seat, source, ability, announced_x=details.get("announced_x"))
        locked = details.get("loyalty_cost_delta")
        if type(locked) is not int or current.delta != locked:
            raise ActivationProposalError("Loyalty price changed after proposal", reason="stale_loyalty_cost")
    original = ability
    ability = selected_equip_price(host, proposal.seat, source, original, details.get(EQUIP_PAYMENT_FIELD))
    from ..cycling_alt_cost import CYCLING_PAYMENT_FIELD, record_card_cycled, selected_cycling_price

    if ability is original:
        ability = selected_cycling_price(host, proposal.seat, source, original, details.get(CYCLING_PAYMENT_FIELD))
    if ability.tap_source or ability.untap_source:
        from .proposal import validate_source_symbols

        validate_source_symbols(host, proposal.seat, source, ability)
    from .commander_identity_life import ACTIVATION_COMMANDER_LIFE_FIELD, commander_identity_life_details

    current_life_price = commander_identity_life_details(host, proposal.seat, ability)
    if current_life_price or ACTIVATION_COMMANDER_LIFE_FIELD in details:
        quoted_life = details.get(ACTIVATION_COMMANDER_LIFE_FIELD)
        if not current_life_price or type(quoted_life) is not int or quoted_life != current_life_price[ACTIVATION_COMMANDER_LIFE_FIELD]:
            raise ActivationProposalError("Commander-identity life price changed after proposal", reason="stale_commander_life_price")
    from .fractional_life_cost import ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD, fractional_life_details

    current_frac_life = fractional_life_details(host, proposal.seat, ability)
    if current_frac_life or ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD in details:
        quoted_frac_life = details.get(ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD)
        if (not current_frac_life or type(quoted_frac_life) is not int
                or quoted_frac_life != current_frac_life[ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD]):
            raise ActivationProposalError("Fractional life price changed after proposal", reason="stale_fractional_life_price")
    if ability.variable_colored_reveal_price is not None:
        from .variable_colored_reveal import revalidate_variable_colored_reveal_payment

        try:
            revalidate_variable_colored_reveal_payment(
                host, proposal.seat, ability.variable_colored_reveal_price,
                details.get("announced_x"), details.get("variable_colored_reveal_payment"),
            )
        except ValueError as exc:
            raise ActivationProposalError(str(exc), reason="stale_colored_reveal_payment") from exc
    if not ability.mana_cost_options:
        from .x_costs import activation_requirements, validate_activation_x_payment
        try:
            snapshot=details.get('static_activation_price') or {}
            response={'x':details.get('announced_x')}
            if snapshot:response['cost_reduction_order']=snapshot['order']
            expected, value = activation_requirements(host,proposal.seat,source,ability,response,targets=proposal.targets)
            if value != details.get("announced_x") or (snapshot and snapshot["requirements"] != expected):
                raise ValueError("Activation quote changed before payment")
            if ability.waterbend is not None:
                expected = _recheck_waterbend(host, proposal.seat, source, ability, expected, details.get("waterbend_payment"))
            raw_option = details.get("mana_cost_option")
            if raw_option is not None:
                from ..casting.optional_life_costs import (
                    BLACK_LIFE_ACTIVATION_OPTION_PREFIX, select_black_life_activation_option,
                )
                proposed = ActivationManaCostOption.from_dict(raw_option)
                if not proposed.option_id.startswith(BLACK_LIFE_ACTIVATION_OPTION_PREFIX):
                    raise ValueError("The selected ability no longer has a complex mana cost")
                mana_option = select_black_life_activation_option(
                    host, proposal.seat, source, ability, expected, proposed.option_id,
                    exclude_sources={source.object_id} if ability.tap_source else (),
                )
                if mana_option.to_dict() != proposed.to_dict():
                    raise ValueError("The activation black-to-life cost changed after proposal construction")
                expected = dict(mana_option.requirements)
            if expected != dict(thaw_json(proposal.requirements)):raise ValueError('Activation mana price changed after proposal')
            if ability.waterbend is None and not announced_artifact_tap_choice(ability):
                validate_activation_x_payment(host, proposal.seat, source, ability, expected)
        except ValueError as exc:raise ActivationProposalError(str(exc),reason='stale_activation_price') from exc
    raw_option = details.get("mana_cost_option")
    mana_option = None
    if ability.mana_cost_options:
        if not isinstance(raw_option, Mapping):
            raise ActivationProposalError(
                "The activation mana cost changed after proposal construction",
                reason="stale_activation_mana_cost",
            )
        try:
            proposed = ActivationManaCostOption.from_dict(raw_option)
            mana_option = select_activation_mana_option(
                host,
                proposal.seat,
                source,
                ability,
                proposed.option_id,
                targets=proposal.targets,
                announced_x=details.get("announced_x"),
            )
        except ValueError as exc:
            raise ActivationProposalError(
                "The activation mana cost is no longer payable",
                status="unpayable",
                reason="stale_activation_mana_cost",
            ) from exc
        if (
            mana_option.to_dict() != proposed.to_dict()
            or dict(mana_option.requirements)
            != dict(thaw_json(proposal.requirements))
        ):
            raise ActivationProposalError(
                "The activation mana cost changed after proposal construction",
                reason="stale_activation_mana_cost",
            )
    elif raw_option is not None:
        from ..casting.optional_life_costs import BLACK_LIFE_ACTIVATION_OPTION_PREFIX
        proposed = ActivationManaCostOption.from_dict(raw_option)
        if not proposed.option_id.startswith(BLACK_LIFE_ACTIVATION_OPTION_PREFIX):
            raise ActivationProposalError(
                "The selected ability no longer has a complex mana cost",
                reason="stale_activation_mana_cost",
            )
        mana_option = proposed
    return source, ability, mana_option, original


def _commit_symbol_costs(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    source: Any,
    ability: ActivatedAbility,
) -> None:
    if (ability.tap_source and getattr(proposal, "artifact_taps", None) is None
            and not any(choice.fixed_tap_cost() is not None for choice in ability.choices)):
        set_permanent_tapped(
            host,
            source.ref,
            actor=proposal.seat,
            tapped=True,
            reason=f"{ability.ability_id} activation cost",
            log=False,
        )
    if ability.exert_source:
        from ...tap_state import exert_permanent

        exert_permanent(host, source, actor=proposal.seat, linked_program=None, trigger_batch=None,
                        activation_price=True)
    if ability.untap_source:
        set_permanent_tapped(
            host,
            source.ref,
            actor=proposal.seat,
            tapped=False,
            untap_cost=True,
            reason=f"{ability.ability_id} activation cost",
            log=False,
        )


def _commit_resource_costs(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    source: Any,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
    mana_option: ActivationManaCostOption | None,
) -> None:
    # Use the price locked before paying any component, even if another
    # payment removed a modifier from the battlefield.
    loyalty_delta = (thaw_json(proposal.details)["loyalty_cost_delta"]
                     if ability.loyalty_delta is not None else None)
    loyalty_prepared = None
    loyalty_event_id = ""
    if loyalty_delta is not None and loyalty_delta > 0:
        payment_id = str(
            response.get("_mana_payment_id") or proposal.fingerprint
        )
        loyalty_event_id = (
            f"counter.cost:{payment_id}:{proposal.source_ref}:"
            f"{proposal.ability_id}:loyalty"
        )
        raw_journal = response.get("_mana_replacement_selections") or {}
        if not isinstance(raw_journal, Mapping):
            raise ActivationProposalError(
                "Activation replacement journal is malformed",
                reason="replacement_journal_malformed",
            )
        selections = raw_journal.get(loyalty_event_id) or ()
        if not isinstance(selections, (list, tuple)):
            raise ActivationProposalError(
                "Activation replacement selections are malformed",
                reason="replacement_journal_malformed",
            )
        try:
            loyalty_prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=source.object_id,
                        counter_name="loyalty",
                        amount=loyalty_delta,
                        placing_player=proposal.seat,
                        source_ref=source.ref,
                        effect_generated=False,
                    ),
                ),
                selections=tuple(selections),
                event_ids=(loyalty_event_id,),
                for_cost=True,
            )
        except CounterPlacementError as exc:
            raise ActivationProposalError(
                str(exc), reason="loyalty_cost_placement"
            ) from exc
    from .payment_commit import commit_activation_life_payment

    commit_activation_life_payment(host, proposal, source, ability, mana_option)
    counter_changes = []
    ticket_payment = getattr(ability, "ticket_payment", 0)
    if type(ticket_payment) is not int or ticket_payment != 0:
        counter_changes.append(ticket_debit(proposal.seat, ticket_payment))
    energy_payment = activation_energy_payment(ability, thaw_json(proposal.details).get("announced_x"))
    if energy_payment:
        counter_changes.append(
            CounterChange(
                "player", proposal.seat, "energy", -energy_payment
            )
        )
    if loyalty_delta is not None and loyalty_delta <= 0:
        counter_changes.append(
            CounterChange(
                "permanent",
                source.object_id,
                "loyalty",
                loyalty_delta,
                expected_zone="battlefield",
                expected_logical_object_id=source.logical_object_id,
            )
        )
    if counter_changes:
        plans = plan_counter_changes(host, counter_changes)
        for transition in plans.transitions:
            if transition.after != transition.before + transition.requested_delta:
                resource = transition.counter_name
                raise ActivationProposalError(
                    f"The source no longer has enough {resource}",
                    status="unpayable",
                    reason=f"{resource}_cost_unpayable",
                )
        commit_counter_changes(host, plans)
    loyalty_applied_delta = 0
    if loyalty_delta is not None and loyalty_delta <= 0:
        loyalty_applied_delta = loyalty_delta
    if loyalty_prepared is not None:
        try:
            result = commit_prepared_counter_placements(
                host,
                loyalty_prepared,
                reason="loyalty activation cost",
                log=False,
            )
        except CounterPlacementError as exc:
            raise ActivationProposalError(
                str(exc), reason="loyalty_cost_placement"
            ) from exc
        loyalty_applied_delta = result[0].placed
    if loyalty_delta is not None:
        from ...loyalty_usage import LOYALTY_TURN_MARKER_FIELD, LOYALTY_USAGE_FIELD, loyalty_usage_after_payment

        usage = loyalty_usage_after_payment(source.annotations, logical_object_id=source.logical_object_id,
                                            turn_sequence=host.state.turn_sequence)
        source.annotations["loyalty_initialized"] = True
        source.annotations[LOYALTY_TURN_MARKER_FIELD] = host.state.turn_sequence
        if usage is None:
            source.annotations.pop(LOYALTY_USAGE_FIELD, None)
        else:
            source.annotations[LOYALTY_USAGE_FIELD] = usage
        host._log(
            proposal.seat,
            "cost.loyalty",
            f"{proposal.seat} paid {source.ref}'s loyalty cost.",
            {
                "source": source.ref,
                "requested_delta": loyalty_delta,
                "applied_delta": loyalty_applied_delta,
                "placed": max(0, loyalty_applied_delta),
                "removed": max(0, -loyalty_applied_delta),
                "loyalty": source.counters.get("loyalty", 0),
                "replacement_event": loyalty_event_id or None,
            },
            importance=1,
            changed_objects=[source.object_id],
            changed_players=[proposal.seat],
        )


def _craft_exile_receipt(cards, materials, paid_objects):
    """Only cards actually in exile can be referenced by a crafted permanent."""
    if [identity for identity, _ in materials] != list(paid_objects):
        raise ActivationProposalError("Craft payment differs from its announcement")
    result = []
    for identity, prior in materials:
        card = cards[identity]
        if card.zone != "exile" or card.is_token:
            continue
        if not card.logical_object_id or card.logical_object_id == prior:
            raise ActivationProposalError("Missing new craft exile identity")
        result.append({"object_id": identity, "logical_object_id": card.logical_object_id})
    return result


def _pay_activation_object_choices(host, proposal, source, ability, response):
    if announced_artifact_tap_choice(ability):
        from .announced_artifact_payment import commit_announced_artifact_taps

        return commit_announced_artifact_taps(host, proposal), None
    if ability.saddle_threshold is not None:
        try:
            paid_objects, context = pay_crew_cost(host, seat=proposal.seat, source=source,
                threshold=ability.saddle_threshold, response=response, kind="saddle")
        except CrewAbilityError as exc:
            raise ActivationProposalError(str(exc), reason="saddle_cost_unpayable") from exc
        special_cost_context = ("saddle", context)
    elif host._crew_threshold(ability) is not None:
        paid_objects, crew_context = host._pay_crew_cost(
            proposal.seat, source, ability, response
        )
        special_cost_context = ("crew", crew_context)
    elif station_cost_choice(ability) is not None:
        try:
            paid_objects, station_context = pay_station_cost(
                host,
                seat=proposal.seat,
                source=source,
                response=response,
            )
        except StationAbilityError as exc:
            raise ActivationProposalError(
                str(exc), reason="station_cost_unpayable"
            ) from exc
        special_cost_context = (STATION_CONTEXT_KEY, station_context)
    elif any(
        choice.fixed_tap_cost() is not None for choice in ability.choices
    ):
        if (
            len(ability.choices) != 1
            or ability.choices[0].fixed_tap_cost() is None
        ):
            raise ActivationProposalError(
                "Fixed tap activation costs cannot be combined",
                reason="tap_cost_unpayable",
            )
        try:
            paid_objects = pay_fixed_tap_cost(
                host,
                seat=proposal.seat,
                source=source,
                choice=ability.choices[0],
                response=response,
                tap_source=ability.tap_source,
                source_zone=(
                    'hand'
                    if ability.forecast
                    else ('graveyard' if ability.zones == ('graveyard',) else 'battlefield')
                ),
            )
        except FixedTapActivationCostError as exc:
            raise ActivationProposalError(
                str(exc), reason="tap_cost_unpayable"
            ) from exc
        special_cost_context = None
    else:
        combat_return_context = fixed_combat_return_cost_context(
            host,
            actor=proposal.seat,
            source=source,
            ability=ability,
            response=response,
        )
        from .paid_characteristic_results import capture_activation_paid_creature_fact
        paid_stat_context = capture_activation_paid_creature_fact(host, proposal, source, ability, response)
        from ..announced_artifact_copy import PAID_GRAVEYARD_COPY_FIELD, paid_graveyard_copy_ability

        if paid_graveyard_copy_ability(ability):
            from ...native_rules import native

            refs = response.get("exile_cards") or response.get("cost_objects") or response.get("cost_cards")
            if not isinstance(refs, (tuple, list)) or len(refs) != 1 or type(refs[0]) is not str:
                raise ActivationProposalError("Choose one artifact to exile from your graveyard")
            try:
                receipt = native.snapshot_paid_graveyard_artifact(
                    host, proposal.seat, refs[0], thaw_json(proposal.details).get("announced_x"),
                )
            except ValueError as exc:
                raise ActivationProposalError(str(exc)) from exc
            paid_stat_context = (PAID_GRAVEYARD_COPY_FIELD, receipt)
        materials = getattr(proposal, "materials", ())
        if materials:
            from ..activation_costs import craft_materials

            if materials != craft_materials(host, proposal.seat, source, ability, response):
                raise ActivationProposalError("Craft material changed during payment")
        from .. import artifact_model_activation as model
        from ...delayed_object_model import PAID_RETURN_CAPABILITY
        from ..sacrifice_battlefield_return import pay_delayed_sacrifice

        payment_program = host.semantics.get(proposal.semantic_key) if proposal.semantic_key and ability.choices else None
        if model.kind(ability) == "paid":
            paid_objects = model.pay(host, proposal.seat, source, ability, response)
            paid_stat_context = model.receipt(host, paid_objects)
        elif payment_program is not None and PAID_RETURN_CAPABILITY in payment_program.capability_dependencies:
            paid_objects, paid_stat_context = pay_delayed_sacrifice(host, proposal, source, ability, response)
        else:
            paid_objects = _pay_selected_object_costs(host, proposal, source, ability, response)
        if materials:
            if paid_stat_context is not None:
                raise ActivationProposalError("Conflicting craft payment facts")
            paid_stat_context = ("craft_materials", _craft_exile_receipt(host.state.cards, materials, paid_objects))
        special_cost_context = (
            (FIXED_COMBAT_RETURN_CONTEXT, combat_return_context)
            if combat_return_context is not None
            else None
        )
        if paid_stat_context is not None:
            if special_cost_context is not None:
                raise ActivationProposalError('Paid creature stats cannot replace another selected-cost fact')
            special_cost_context = paid_stat_context
    return paid_objects, special_cost_context


def _pay_object_and_mana_costs(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    source: Any,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
) -> tuple[
    list[str],
    list[dict[str, Any]],
    dict[str, int],
    tuple[str, Mapping[str, Any]] | None,
]:
    if ability.waterbend is not None:
        from ..waterbend_payments import pay_activation_waterbend
        return pay_activation_waterbend(host,proposal,source,ability,response)
    from ..forage import has_forage_cost, pay_forage_activation_costs
    if has_forage_cost(ability):
        return pay_forage_activation_costs(host, proposal, source, response)
    from ..mana_pool_payment import MANA_POOL_PAYMENT_FIELD

    requirements = dict(thaw_json(proposal.requirements))
    raw_mana_option = thaw_json(proposal.details).get("mana_cost_option")
    mana_option = ActivationManaCostOption.from_dict(raw_mana_option) if isinstance(raw_mana_option, Mapping) else None
    snow_required = mana_option.snow_payment if mana_option is not None else 0
    has_mana_payment = bool(sum(requirements.values()) or snow_required or MANA_POOL_PAYMENT_FIELD in response)
    source_zone = source.zone
    # The original creature can leave while paying another part of the cost.
    source_type_line = (
        str(host._effective_card_data(source).get("type_line") or "")
        if has_mana_payment and source_zone == "battlefield" else None
    )
    from ..selected_counter_costs import (
        BLIGHT_ACTIVATION_COST_KIND, mana_first_counter_cost_choice, pay_mana_first_counter_cost,
        reserve_mana_first_counter_payer,
    )

    from ..selected_untap_price import selected_untap_choice
    from .selected_untap_payment import (
        announce_selected_untaps, pay_selected_untaps, selected_untap_source_reservation,
    )

    from ..linked_vehicle_token import has_vehicle_component_cost, pay_components

    vehicle_cost = has_vehicle_component_cost(ability)
    counter_choice = mana_first_counter_cost_choice(ability)
    untap_choice = selected_untap_choice(ability)
    blight = counter_choice is not None and counter_choice.kind == BLIGHT_ACTIVATION_COST_KIND
    if counter_choice is not None:
        payer_identity = reserve_mana_first_counter_payer(host, proposal, ability, counter_choice, response)
        paid_objects, special_cost_context = [], None
    elif untap_choice is not None:
        selections = announce_selected_untaps(host, proposal.seat, source, untap_choice, response)
        untap_source_incarnation = source.logical_object_id
        paid_objects, special_cost_context = [], None
    elif vehicle_cost:
        paid_objects, special_cost_context = [], None
    else:
        paid_objects, special_cost_context = _pay_activation_object_choices(host, proposal, source, ability, response)
    spent: dict[str, int] = {}
    activations: list[dict[str, Any]] = []
    mana_response = response
    mana_journal = None
    if blight and isinstance(response.get("_mana_replacement_selections"), Mapping):
        from ...cost_payments import ExactManaReplacementReplay

        mana_journal = ExactManaReplacementReplay(
            response["_mana_replacement_selections"], response.get("_mana_payment_id"),
        )
        mana_response = {**response, "_mana_replacement_selections": mana_journal}
    payer_protection = {"preserve_source_id": payer_identity[0]} if counter_choice is not None else {}
    if untap_choice is not None:
        payer_protection = selected_untap_source_reservation(source, selections)
    elif vehicle_cost:
        payer_protection = {"preserve_source_id": source.object_id}
    if has_mana_payment:
        from ..class_level_restricted_mana import class_level_context
        base_context=draw_spend_context(host,source,ability,ability_mana_spend_context(
            str(host._effective_card_data(source).get("type_line") or ""),
            source_zone=source_zone,source_type_line=source_type_line,activation_id=ability.ability_id,payer=proposal.seat,
            source_colors=ability_source_colors_if_relevant(host, proposal.seat, source),
            has_x=ability_has_x_if_relevant(host, proposal.seat, ability),
            has_c=ability_has_c_if_relevant(host, proposal.seat, ability)))
        mana_payment = host._pay_for_cost(
            proposal.seat,
            requirements,
            mana_response,
            spend_context=class_level_context(host,source,ability,base_context),
            snow_required=snow_required,
            **payer_protection,
        )
        spent, activations = mana_payment.spent, mana_payment.activations
    if mana_journal is not None:
        mana_journal.validate()
    if counter_choice is not None:
        paid_objects = pay_mana_first_counter_cost(host, proposal, source, ability, counter_choice, payer_identity, response)
    elif untap_choice is not None:
        paid_objects = pay_selected_untaps(host, proposal.seat, source, ability, selections,
                                          source_incarnation=untap_source_incarnation)
    elif vehicle_cost:
        paid_objects, special_cost_context = pay_components(host, proposal, source, ability, response)
    return paid_objects, activations, spent, special_cost_context


def _pay_selected_object_costs(host, proposal, source, ability, response):
    seat = proposal.seat
    from ..exile_creature_value_mana import is_ability as is_exile_creature_mana, pay as pay_exile_creature_mana

    if is_exile_creature_mana(ability):
        payment = thaw_json(proposal.details).get("exile_creature_mana_payment")
        return pay_exile_creature_mana(host, seat, source, ability, response, payment)
    from .announced_selected_zone_cost import announced_selected_zone_cost_choice, pay_announced_selected_zone_cost

    if choice := announced_selected_zone_cost_choice(ability):
        return pay_announced_selected_zone_cost(host, seat, ability, choice, response)
    from ..selected_counter_costs import (
        DISTRIBUTED_PLUS_COUNTER_COST_KIND, SELECTED_PLUS_COUNTER_COST_KIND,
        SELECTED_PERMANENT_COUNTER_COST_KIND, TIME_COUNTER_COST_KIND,
        pay_selected_counter_cost,
    )
    if any(choice.kind in {
        SELECTED_PLUS_COUNTER_COST_KIND, DISTRIBUTED_PLUS_COUNTER_COST_KIND,
        SELECTED_PERMANENT_COUNTER_COST_KIND, TIME_COUNTER_COST_KIND,
    }
           for choice in ability.choices):
        try:
            return pay_selected_counter_cost(host, seat, source, ability, response)
        except ValueError as exc:
            raise ActivationProposalError(str(exc), reason='selected_counter_cost_unpayable') from exc
    if ability.random_discard_payment:
        from .random_discard_costs import pay_random_discard_activation_cost
        return pay_random_discard_activation_cost(host,seat,source,ability,response)
    if (len(ability.choices) == 1 and (ability.choices[0].count > 1 or ability.choices[0].count_parameter is not None)
            and ability.choices[0].fixed_zone_change_cost() is not None):
        from ..activation_costs import pay_counted_zone_change_activation_cost
        return pay_counted_zone_change_activation_cost(
            host, actor=seat, source=source, choice=ability.choices[0], response=response,
            announced_x=thaw_json(proposal.details).get("announced_x"),
        )
    return host._pay_ability_choice_costs(seat, source, ability, response)


def _commit_activation_resource_costs(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    source: Any,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
    mana_option: ActivationManaCostOption | None,
) -> None:
    try:
        commit_source_counter_removal_cost(host, source, ability, response=response)
    except SourceCounterActivationCostError as exc:
        raise ActivationProposalError(
            str(exc),
            status="unpayable",
            reason="source_counter_cost_unpayable",
        ) from exc
    _commit_resource_costs(
        host,
        proposal,
        source,
        ability,
        response,
        mana_option,
    )


def _commit_source_cost(
    host: ActivationCommitHost,
    source: Any,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
    *, actor: str | None = None, source_incarnation: str | None = None,
) -> str:
    from ..whole_hand_mana import is_whole_hand_mana_ability

    if is_whole_hand_mana_ability(ability):
        return "battlefield"
    origin = source.zone
    destination = None
    if ability.discard_source:
        if source.zone != "hand":
            raise ActivationProposalError(
                "Discard-this-card cost requires the source in hand"
            )
        destination = "graveyard"
    elif ability.sacrifice_source:
        from ...sacrifice_prohibition_model import sacrifice_is_prohibited

        if sacrifice_is_prohibited(host.state, source):
            raise ActivationProposalError("The source cannot be sacrificed")
        if source.zone != "battlefield":
            raise ActivationProposalError(
                "Sacrifice-source cost requires the source on the battlefield"
            )
        destination = "graveyard"
    elif ability.exile_source:
        if ability.ability_id.startswith("craft_") and (
            origin != "battlefield" or source.controller != actor
            or source.logical_object_id != source_incarnation or source.phased_out
        ):
            raise ActivationProposalError("The original craft source is no longer available")
        destination = "exile"
    elif ability.announced_energy_reanimation or ability.source_hand_return:
        if origin != "battlefield" or source.controller != actor or source.logical_object_id != source_incarnation:
            raise ActivationProposalError("The original controlled source is unavailable for its return cost")
        destination = "hand"
    elif ability.source_library_bottom:
        if origin != "battlefield" or source.controller != actor:
            raise ActivationProposalError("Owner-library-bottom cost requires the controlled battlefield source")
        destination = "library"
    if destination is not None:
        from ...semantic_runtime.zone_life_followup import zone_result_cost_selections

        raw_journal = response.get("_mana_replacement_selections") or {}
        if not isinstance(raw_journal, Mapping):
            raise ActivationProposalError(
                "Activation replacement journal is malformed",
                reason="replacement_journal_malformed",
            )
        zone_entries = tuple(
            (event_id, selections)
            for event_id, selections in raw_journal.items()
            if type(event_id) is str
            and event_id.startswith("zone.change:")
        )
        if ability.announced_energy_reanimation and zone_entries:
            from ..activation_zone_change_costs import energy_reanimation_replacement_entries

            refs, scoped = energy_reanimation_replacement_entries(response, zone_entries)
            if refs[0] != source.ref:
                raise ActivationProposalError("Energy reanimation return journal names the wrong source")
            zone_entries = (scoped[source.ref],) if source.ref in scoped else ()
        if len(zone_entries) > 1 or any(
            not event_id.endswith(f":{source.ref}")
            for event_id, _selections in zone_entries
        ):
            raise ActivationProposalError(
                "Activation source-cost replacement journal is ambiguous",
                reason="replacement_journal_malformed",
            )
        selections = zone_entries[0][1] if zone_entries else ()
        if not isinstance(selections, (list, tuple)):
            raise ActivationProposalError(
                "Activation source-cost replacement selections are malformed",
                reason="replacement_journal_malformed",
            )
        selections = (*selections, *zone_result_cost_selections(raw_journal, source.ref))
        if origin == "hand" and ability.exile_source and ability.mana_ability:
            from ...mana_mode_effects import pay_hand_exile_mana_cost

            pay_hand_exile_mana_cost(host, actor, source, replacement_selections=tuple(selections))
            return origin
        host.move_card(
            source.object_id,
            destination,
            reason="activated ability cost",
            semantic_events=True,
            position="bottom" if ability.source_library_bottom else "top",
            replacement_selections=tuple(selections),
            transition_kind=(
                ZoneTransitionKind.DISCARD
                if ability.discard_source
                else ZoneTransitionKind.SACRIFICE
                if ability.sacrifice_source
                else ZoneTransitionKind.ORDINARY
            ),
        )
    return origin


def _activation_payment_context(host,paid_objects,special_cost_context):
    """Finalize paid-object facts without replacing announced source information."""
    if special_cost_context is not None:
        from ..paid_artifact_library_search import validate_paid_artifact_search_payment
        from .paid_mana_value_damage import validate_paid_damage_mana_value_payment

        validate_paid_artifact_search_payment(paid_objects, special_cost_context)
        from .paid_characteristic_price import PAID_ENCHANTMENT_MANA_VALUE_CONTEXT

        if (special_cost_context[0] == PAID_ENCHANTMENT_MANA_VALUE_CONTEXT
                and list(paid_objects) != [special_cost_context[1]["paid_object_id"]]):
            raise ActivationProposalError("The paid enchantment did not match the captured mana value")
        validate_paid_damage_mana_value_payment(paid_objects, special_cost_context)
    from copy import deepcopy

    snapshots = [deepcopy(host._target_snapshot(host.state.cards[object_id].ref)) for object_id in paid_objects]
    return {
        "cost_objects": [
            host.state.cards[object_id].ref for object_id in paid_objects
        ],
        "cost_object_snapshots": snapshots,
        **(
            {
                special_cost_context[0]: deepcopy(thaw_value(special_cost_context[1]))
            }
            if special_cost_context is not None
            else {}
        ),
        "cost_mana_value_plus_one": (
            float(snapshots[0].get("mana_value", 0)) + 1
            if len(snapshots) == 1
            else None
        ),
    }


def _activation_stack_item(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    source: Any,
    source_logical_object_id: str,
    ability: ActivatedAbility,
    response: Mapping[str, Any],
    paid_objects: Sequence[str],
    attachment_snapshot: SourceAttachmentSnapshot | None,
    special_cost_context: tuple[str, Mapping[str, Any]] | None,
    source_activation_context: Mapping[str, Any] | None,
    *, announcement: StackItem | None = None,
) -> StackItem:
    details = dict(thaw_json(proposal.details))
    payment_context = _activation_payment_context(host,paid_objects,special_cost_context)
    if "craft_materials" in payment_context:
        # The pre-cost source snapshot identifies the ability, not its return subject.
        payment_context["craft_exile_identity"] = (
            source.logical_object_id if source.zone == "exile" and not source.is_token else None
        )
    if announcement is not None:
        announcement.context.update(payment_context)
        announcement.context.update(source_activation_context or {})
        return announcement
    from ...announced_counter_allocation import announce_target_allocations

    allocation_context: dict[str, Any] = {}
    if details.get("target_schema_override") is not None:
        _alloc_schema = details["target_schema_override"]
    elif getattr(proposal, "semantic_key", None) and hasattr(getattr(host, "semantics", None), "program"):
        _prog = host.semantics.program(proposal.semantic_key)
        _alloc_schema = _prog.target_schema if _prog is not None else None
    else:
        _alloc_schema = None
    if isinstance(_alloc_schema, Mapping) and proposal.targets:
        try:
            allocation_context = announce_target_allocations(
                _alloc_schema, proposal.targets, response, trigger_creation=True,
            )
        except ValueError as exc:
            raise ActivationProposalError(str(exc), reason="invalid_allocation") from exc
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="activated_ability",
        controller=proposal.seat,
        label=str(
            response.get("label")
            or f"{host.display_name(source.object_id)} — {ability.effect_text}"
        ),
        source_object_id=source.object_id,
        semantic_key=str(proposal.semantic_key or ""),
        targets=list(proposal.targets),
        modes=list(details.get("selected_modes") or []),
        x_value=details.get('announced_x'),
        notes=str(response.get("note") or ""),
        visibility=list(host.seats),
        context={
            "source_logical_object_id": source_logical_object_id,
            **({"activation_grantor": ability.activation_grantor} if ability.activation_grantor is not None else {}),
            **activation_transform_context(host,proposal,source),
            **(
                {
                    "source_attachment_snapshot": (
                        attachment_snapshot.to_dict()
                    )
                }
                if attachment_snapshot is not None
                else {}
            ),
            **dict(details.get("builtin_context") or {}),
            **dict(source_activation_context or {}),
            **allocation_context,
            "target_groups": thaw_json(proposal.target_groups),
            "target_snapshots": thaw_json(proposal.target_snapshots),
            "targets_revalidated": False,
            "targets_chosen_at_creation": True,
            **(
                {"target_schema_override": details["target_schema_override"]}
                if details.get("target_schema_override") is not None
                else {}
            ),
            **payment_context,
        },
    )


def _cycling_event_snapshot(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    source: Any,
    program: Any,
    ability: Any,
) -> tuple[Any, Mapping[str, Any], str] | None:
    if not ability.discard_source:
        return None
    from ..hand_zone_cycling_grant import (
        granted_cycling_event_snapshot,
        is_granted_hand_zone_cycling_ability,
    )

    if is_granted_hand_zone_cycling_ability(ability):
        snapshot = granted_cycling_event_snapshot(host, proposal, source, ability)
        if snapshot is None:
            raise GameRuleError("Cycling requires the original hand source")
        return snapshot
    if program is None:
        return None

    from ...semantic_runtime.cycling_abilities import cycling_specs_from_descriptors
    from .ability_kinds import activation_matches_cost_scope

    try:
        specs = cycling_specs_from_descriptors(program.handlers)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if specs:
        spec = next((s for s in specs if s.ability_id == proposal.ability_id), None)
        if spec is None:
            # Never fall back to program-wide coverage for a different ability.
            return None
        # Use the same trusted descriptor comparison as cost modifiers. A
        # matching line number alone does not establish payment identity.
        if (ability.builtin_semantic_key != program.key
                or not activation_matches_cost_scope(host, source, ability, "cycling")):
            raise GameRuleError("Cycling cost does not match its bound activation")
        kind = CyclingActivation(spec).event_kind
    elif CYCLING_MECHANIC_ID in {str(value).casefold() for value in program.coverage}:
        # Legacy reviewed programs may retain only the catalog activation.
        if ability.zones != ("hand",) or ability.effect_text != "Draw a card.":
            return None
        kind = "cycling"
    else:
        return None
    if source.zone != "hand" or proposal.source_zone != "hand":
        raise GameRuleError("Cycling requires the original hand source")
    return (
        copy.deepcopy(source),
        copy.deepcopy(host._effective_card_data(source)),
        kind,
    )


@dataclass(frozen=True)
class _PaidCycling:
    """Keep the destination private to commit, separate from paid X and replay."""
    origin: tuple[Any, Mapping[str, Any], str]
    incarnation: str
    destination: str

    def __iter__(self):
        return iter(self.origin)


def _cycling_discard(host, source):
    discarded = host.state.cards.get(source.object_id)
    if (discarded is None or discarded.ref != source.ref
            or discarded.logical_object_id == source.logical_object_id):
        raise GameRuleError("Cycling requires a committed discard of the activation source")
    return discarded


def _dispatch_cycling_event(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    item: StackItem,
    snapshot: _PaidCycling | tuple[Any, Mapping[str, Any], str] | None,
) -> None:
    if snapshot is None:
        return
    source, characteristics, cycling_kind = snapshot
    # A redirected discard still pays the cost. Discovery uses the printed
    # hand ability, while the resulting card must be its new incarnation.
    discarded = _cycling_discard(host, source)
    if item.source_object_id != source.object_id:
        raise GameRuleError("Cycling requires a committed discard of the activation source")
    if isinstance(snapshot, _PaidCycling) and (
        discarded.logical_object_id != snapshot.incarnation or discarded.zone != snapshot.destination
    ):
        raise GameRuleError("Cycling discard changed before trigger discovery")
    paid_x = {}
    if cycling_kind == "variable_cycling":
        from ..cycling_activation_x import paid_cycling_x_context

        paid_x = paid_cycling_x_context(item, source)
        cycling_kind = "cycling"
    event_sources = tuple(
        observer for observer in host._semantic_event_sources(zones={"battlefield"})
        if observer.object_id != source.object_id
    ) + (source,)
    trigger_batch: list[StackItem] = []
    from ..cycling_alt_cost import record_card_cycled

    record_card_cycled(host, proposal.seat, source.logical_object_id)
    host._dispatch_semantic_event(
        "card.cycled",
        {
            "event_id": item.stack_id,
            "card": source.ref,
            "player": proposal.seat,
            "controller": proposal.seat,
            "owner": source.owner,
            "cycling_kind": cycling_kind,
            **paid_x,
        },
        sources=event_sources,
        source_zones={source.object_id: "hand"},
        source_characteristics={source.object_id: characteristics},
        trigger_batch=trigger_batch,
    )
    enqueue_trigger_batch(host, trigger_batch)


def _activation_attachment_effects(program, proposal):
    if program is None:
        return ()
    schema = program.target_schema or {}
    if "modes" not in schema:
        return program.effects
    from ...attachment_references import ATTACHMENT_INFORMATION_CAPABILITY

    if ATTACHMENT_INFORMATION_CAPABILITY not in program.capability_dependencies:
        return program.effects
    details = thaw_json(proposal.details)
    modes = (details.get("target_schema_override") or schema).get("modes", {})
    from ..fixed_resolution_characteristic_shapes import EQUIPPED_STAT_REFERENCE

    # Versioned Equipment modifiers need departure information from the chosen
    # branch. Legacy modal instructions keep their recorded attachment context.
    equipped = EQUIPPED_STAT_REFERENCE.to_dict()
    chosen_effects = (
        effect for mode in details.get("selected_modes", ())
        for effect in modes.get(mode, {}).get("effects", ())
        if effect.get("op") == "modify_stats_until_end_of_turn" and effect.get("card") == equipped
    )
    return (*program.effects, *chosen_effects)


def _source_attachment_snapshot(host: ActivationCommitHost, source: Any, effects):
    relation = required_attachment_relation(effects)
    return capture_source_attachment_snapshot(
        host.state.cards, source, relation, players=getattr(host.state, "players", None),
    ) if relation is not None else None


def _dispatch_ninjutsu_activation(host, proposal, item, program, ability):
    from ...semantic_runtime.combat_entry_activations import is_fixed_ninjutsu_activation

    if (FIXED_COMBAT_RETURN_CONTEXT not in item.context
            or not host.semantics.programs_for_event(NINJUTSU_ACTIVATED_EVENT)
            or not is_fixed_ninjutsu_activation(program, ability)
            or not host.semantic_program_is_current_trusted(program)):
        return
    triggers: list[StackItem] = []
    host._dispatch_semantic_event(
        NINJUTSU_ACTIVATED_EVENT,
        {"event_id": item.stack_id, "player": proposal.seat},
        sources=tuple(host._semantic_event_sources(zones={"battlefield"})),
        trigger_batch=triggers,
    )
    enqueue_trigger_batch(host, triggers)


def _dispatch_completed_activation_triggers(host, proposal, item, program, ability, cycling_snapshot, creature_activation):
    _dispatch_cycling_event(host, proposal, item, cycling_snapshot)
    _dispatch_ninjutsu_activation(host, proposal, item, program, ability)
    publish_creature_ability_activation(host, creature_activation, ability=ability)
    from ..nonmana_activation_copy import publish_nonmana_activation_copy_occurrence

    publish_nonmana_activation_copy_occurrence(
        host, item, source_types=creature_activation.nonmana_source_types if creature_activation else (),
    )
    from ...semantic_runtime.mana_casting_07_runtime import bill_potts_activation_trigger_items

    bill_potts_triggers = bill_potts_activation_trigger_items(host, item, ability)
    if bill_potts_triggers:
        enqueue_trigger_batch(host, bill_potts_triggers)
    from ..unbound_flourishing import (
        COPY_MARKER_FIELD,
        COPY_X_OPERATION,
        MECHANIC as UNBOUND_MECHANIC,
        UNBOUND_NAME,
        unbound_flourishing_activation_trigger_descriptors,
    )

    uf_descriptors = unbound_flourishing_activation_trigger_descriptors(
        host, item=item, ability=ability,
    )
    if uf_descriptors:
        cards_by_ref = {
            str(getattr(card, "ref", "")): card
            for card in getattr(getattr(host, "state", None), "cards", {}).values()
        }
        uf_triggers: list[StackItem] = []
        for desc in uf_descriptors:
            src_card = cards_by_ref.get(desc.get("source_ref", ""))
            ref = host._next_ref("S")
            uf_triggers.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=desc["controller"],
                    label=f"{UNBOUND_NAME} — copy {item.label}",
                    source_object_id=(
                        src_card.object_id if src_card is not None else item.source_object_id
                    ),
                    semantic_key=f"{UNBOUND_MECHANIC}:copy_ability",
                    visibility=list(host.seats),
                    context={
                        "op": COPY_X_OPERATION,
                        COPY_MARKER_FIELD: 1,
                        "unbound_flourishing_descriptor": copy.deepcopy(desc),
                        "stack": item.ref,
                    },
                )
            )
        enqueue_trigger_batch(host, uf_triggers)
    from ..creature_ability_activation import publish_loyalty_ability_activation

    publish_loyalty_ability_activation(host, item, ability)


def commit_activation(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    response: Mapping[str, Any],
) -> None:
    if "cost_option" in response:
        quoted = thaw_json(proposal.details).get("mana_cost_option")
        if quoted is not None and response["cost_option"] != ActivationManaCostOption.from_dict(quoted).option_id:
            raise ActivationProposalError("Activation option changed after proposal", reason="stale_activation_mana_cost")
    from ...conditional_exile_return import commit_activation_with_conditional_returns
    commit_activation_with_conditional_returns(host,proposal,response)


def _publish_activation_stack_placement(host, proposal, source, ability, item, *, append, targets_announced):
    """Publish paid reveals and the final placement through the ordinary stack owners."""
    from ..target_announcements import dispatch_target_announcements

    if append:
        host.state.stack.append(item)
    from .variable_colored_reveal import commit_activation_reveal_price
    commit_activation_reveal_price(host, proposal, source, ability, item)
    if append:
        # Earlier replay versions can lack a prepayment stack frame.
        from .revealed_hand_land_entry import reveal_activated_hand_land_entry_source
        reveal_activated_hand_land_entry_source(host, proposal, source, item)
    if not targets_announced:
        dispatch_target_announcements(host, item)
    from ..crime import record_crime_for_stack_placement
    record_crime_for_stack_placement(host,item)
    if not targets_announced:
        collect_ward_occurrences(host, item)


def _log_committed_activation(host, proposal, source, item, ability, *, origin,
                              spent, activations, paid_objects, mana_option):
    from .payment_commit import activation_life_payment_amount
    from ..activation_counter_cost import committed_counter_cost_log

    from copy import deepcopy

    host._log(
        proposal.seat,
        "stack.activate",
        f"{proposal.seat} activated {item.ref}: {item.label}.",
        {
            "stack": item.ref,
            "source": source.ref,
            "ability": ability.ability_id,
            "from": origin,
            "requirements": thaw_json(proposal.requirements),
            "payment": {key: value for key, value in spent.items() if value},
            "mana_sources": [
                {
                    "source": activation.get("source_ref"),
                    "bundle": deepcopy(activation.get("bundle")),
                }
                for activation in activations
            ],
            "cost_objects": [
                host.state.cards[object_id].ref for object_id in paid_objects
            ],
            "targets": list(item.targets),
            "modes": list(item.modes),
            "life_paid": activation_life_payment_amount(ability, proposal.details, mana_option),
            **({"tickets_paid": ability.ticket_payment} if getattr(ability, "ticket_payment", 0) else {}),
            "energy_paid": activation_energy_payment(ability, thaw_json(proposal.details).get("announced_x")),
            "source_counter_cost": committed_counter_cost_log(ability, thaw_json(proposal.details).get("announced_x")),
        },
        importance=2,
        changed_objects=[source.object_id, *paid_objects],
        changed_players=[proposal.seat],
    )


def _activation_source_and_mana_information(
    host, proposal, program, source, ability, response, source_incarnation, paid_objects, paid_cost_fact,
):
    from ...public_quantity_mana_runtime import capture_mana_source_information
    from ..exile_creature_value_mana import committed_information, is_ability as is_exile_creature_mana
    from ..sacrificed_source_inheritance import capture as capture_sacrificed_source_inheritance
    from ..verse_counter_upkeep_enchantment import capture_sacrificed_source_verse_lki

    selected_creature_mana = is_exile_creature_mana(ability)
    if selected_creature_mana:
        receipt = thaw_json(proposal.details)["exile_creature_mana_payment"]
        information = committed_information(host, receipt, paid_objects)
    else:
        information = capture_mana_source_information(
            host, proposal.seat, source, ability, paid_objects=paid_objects, paid_cost_fact=paid_cost_fact,
        )
    sacrificed_source_facts = capture_sacrificed_source_inheritance(host, program, source)
    if sacrificed_source_facts and (
        not ability.sacrifice_source or source.logical_object_id != source_incarnation
        or source.phased_out or source.controller != proposal.seat
    ):
        raise ActivationProposalError("The original sacrifice source changed before payment", reason="stale_source")
    if sacrificed_source_facts:
        from ..sacrificed_source_inheritance import CONTEXT

        # Every retry pays again after rollback. Compare the native receipt
        # against this attempt's live source immediately before zone change.
        receipt = sacrificed_source_facts.get(CONTEXT)
        if (
            host.state.cards.get(source.object_id) is not source
            or not isinstance(receipt, dict)
            or receipt.get("source") != source.ref
            or receipt.get("source_identity") != source_incarnation
            or receipt.get("semantic_key") != program.key
            or receipt.get("counters") != sorted(
                (name, count) for name, count in source.counters.items() if count
            )
        ):
            raise ActivationProposalError("Stale sacrifice counter snapshot", reason="stale_source")
    verse_lki_facts = capture_sacrificed_source_verse_lki(host, program, source)
    if verse_lki_facts:
        if (
            not ability.sacrifice_source or source.logical_object_id != source_incarnation
            or source.phased_out or source.controller != proposal.seat
        ):
            raise ActivationProposalError("The original sacrifice source changed before verse LKI payment", reason="stale_source")
        sacrificed_source_facts = {**(sacrificed_source_facts or {}), **verse_lki_facts}
    origin = _commit_source_cost(host, source, ability, response, actor=proposal.seat, source_incarnation=source_incarnation)
    return ("battlefield" if selected_creature_mana else origin), information, sacrificed_source_facts


def _commit_activation_costs_and_stack(
    host: ActivationCommitHost,
    proposal: ActivationProposal,
    response: Mapping[str, Any],
) -> bool | None:
    """Commit one revalidated activation proposal through typed state owners."""

    from ...cost_payments import mana_payment_mode
    from ...loyalty_permission_history import capture_planeswalker_loyalty_payment
    from ..matching_discard_counter import bound_target, is_matching_counter, validate_pair
    from ...spell_mana_counts import is_treasure_mana_source

    # Zero and special prices can skip pay_for_cost. Check the submitted
    # declaration before any announcement, symbol cost or resource change.
    mana_payment_mode(response)
    # These checks read the same state before payment or continuity mutations.
    with characteristic_read_frame(host):
        source, ability, mana_option, original = _revalidate_activation(host, proposal)

        from .proposal import validate_activation_announcement

        if ability.mana_ability:
            from ...mana_ability_runtime import require_untargeted_mana
            require_untargeted_mana(ability)
        validate_activation_announcement(proposal, source, response, host=host, original=original)
        if proposal.delegated is not None:
            response = proposal.delegated.response()
        if announced_artifact_tap_choice(ability):
            from .announced_artifact_payment import revalidate_announced_artifact_taps

            revalidate_announced_artifact_taps(host, proposal, source, ability, response)
        loyalty_payment = capture_planeswalker_loyalty_payment(host, proposal.seat, source, ability)
        program = host.semantics.get(proposal.semantic_key)

        if is_matching_counter(program):
            price = validate_pair(host, proposal.seat, ability, proposal.targets, response)
            details = thaw_json(proposal.details)
            if (details.get("matching_discard_price") != price
                    or details.get("target_schema_override") != bound_target(price["value"])):
                raise GameRuleError("The matched discard and target changed before payment")
        creature_activation = capture_creature_ability_activation(host, proposal.seat, source, nonmana=not ability.mana_ability)
        source_logical_object_id = source.logical_object_id

        mana_types, mana_subtypes, mana_supertypes = host._type_parts(
            str(host._effective_card_data(source).get("type_line") or "")
        ) if ability.mana_ability else ((), (), ())
        source_was_treasure = source.zone == "battlefield" and is_treasure_mana_source(host.state, mana_types, mana_subtypes)

    from contextlib import nullcontext
    from ...mana_activation import pending_mana_ability
    from ..casting.commit import active_process_draw_hold, process_draw_hold_scope

    guard = pending_mana_ability(host, source, ability.ability_id) if ability.mana_ability else nullcontext()
    draw_guard = (
        nullcontext()
        if ability.mana_ability and active_process_draw_hold() is not None
        else process_draw_hold_scope(
            host,
            process_kind="activate",
            process_id=f"activate:{proposal.fingerprint}",
        )
    )
    with guard, draw_guard:
        return _pay_and_publish_activation(
            host, proposal, response, source, ability, mana_option, original, loyalty_payment, program,
            creature_activation, source_logical_object_id, mana_supertypes, source_was_treasure,
        )


def _pay_and_publish_activation(
    host, proposal, response, source, ability, mana_option, original, loyalty_payment, program,
    creature_activation, source_logical_object_id, mana_supertypes, source_was_treasure,
):
    from ...loyalty_permission_history import record_planeswalker_loyalty_payment
    from ..ordered_source_owner_hand_entry import capture_source_owner_draw_land
    from ..linked_exile_activations import capture_self_linked_activation, retain_committed_self_activation_form

    from ..casting.commit import _StackPayment
    from ..casting.model import CastProposalError

    prior_payments = () if ability.mana_ability else _StackPayment.history(host.state.stack)
    source_owner_context = capture_source_owner_draw_land(program, source)
    try:
        linked_exile_context = capture_self_linked_activation(host, program, source, original)
        from ..linked_graveyard_mana import capture_graveyard_count_exile_source

        linked_count_context = capture_graveyard_count_exile_source(source, program)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    duration_tracked, duration_snapshot = capture_control_duration(
        host, program, source, source_logical_object_id,
    )
    cycling_snapshot = _cycling_event_snapshot(
        host,
        proposal,
        source,
        program,
        original,
    )
    from ...transmute import capture_transmute_discard
    transmute_context = capture_transmute_discard(host, program, source)
    linked_life = {}
    if program is not None and any("linked_entry_life" in effect for effect in program.effects):
        from ..entry_pay_life_counters import linked_program_dependencies

        record = source.annotations.get("linked_entry_life")
        if (not linked_program_dependencies(program) or not host.semantic_program_is_current_trusted(program)
                or not isinstance(record, Mapping) or set(record) != {"incarnation", "amount"}
                or record["incarnation"] != source.logical_object_id
                or type(record["amount"]) is not int or record["amount"] < 0):
            raise GameRuleError("The activation lost its linked entry payment")
        linked_life = {"linked_entry_life": record["amount"]}
    attachment_effects = _activation_attachment_effects(program, proposal)
    attachment_snapshot = _source_attachment_snapshot(host, source, attachment_effects)
    from ..attachment_controller_information import capture_attachment_controller_context
    attachment_controller_context=(capture_attachment_controller_context(host.state.cards,program,attachment_snapshot)
        if attachment_snapshot is not None and program is not None else {})
    from ...designation_prevention import capture_program_designation_information, DESIGNATION_INFORMATION_FIELD
    designation_information = capture_program_designation_information(source, program)
    if not ability.mana_ability:
        clear_mana_undo_stack(host.state.players[proposal.seat].stats)
    from ...chosen_color_mana_runtime import capture_chosen_color_mana_source
    chosen_source_information = capture_chosen_color_mana_source(source, ability)
    from .payment_commit import announce_targeted_activation, capture_activation_mana_lots, commit_activation_payments
    from ...triggered_mana import ability_mana_source, land_ability_origin
    mana_origin = {} if ability.mana_ability else land_ability_origin(host, source)
    producer_ref = source.ref
    if ability.mana_ability:
        from ...mana_ability_runtime import activated_mana_spending_rule

        # A source can leave as a cost, losing both its incarnation and choices.
        spending_rule = activated_mana_spending_rule(ability, source, proposal.seat)
    from ...activation_usage import ActivationUsageError, activation_marker, begin_activation_usage

    try:
        begin_activation_usage(host.state.players[proposal.seat], ability.activation_limit, host.state.turn_sequence)
    except ActivationUsageError as exc:
        raise ActivationProposalError(str(exc), reason="malformed_exhaust_history") from exc
    # A tap can publish nested events. Reserve the seat before that boundary.
    trigger_source = ability_mana_source(host, source, tap_source=ability.tap_source) if ability.mana_ability else None
    if ability.forecast:
        from ...forecast import begin_forecast_reveal
        begin_forecast_reveal(host, proposal.seat, source)
    announcement = announce_targeted_activation(host,proposal,source,ability,response,attachment_snapshot,transmute_context)
    from ..target_announcements import announce_initial_target_triggers
    initial_targets_announced = announce_initial_target_triggers(host, announcement)
    previous_activation = activation_marker(source) if ability.mana_ability else None
    from ...semantic_runtime.combat_triggers_11_runtime import (
        MR_HOUSE_ACTIVATE_OP,
        MR_HOUSE_TREASURE_MANA_CONTEXT,
        count_consumed_treasure_mana,
    )
    capture_mr_house_treasure = (
        not ability.mana_ability
        and program is not None
        and any(e.get("op") == MR_HOUSE_ACTIVATE_OP for e in getattr(program, "effects", ()))
    )
    capture_lots, lots_before = capture_activation_mana_lots(host, proposal, ability, capture_mr_house_treasure)
    paid_objects, activations, spent, special_cost_context = commit_activation_payments(
        host, proposal, source, ability, response, mana_option,
    )
    consumed_lots = ()
    if capture_lots and lots_before and not activations:
        from ...mana_provenance import diff_consumed_lots, mana_origin_lots

        consumed_lots = diff_consumed_lots(lots_before, mana_origin_lots(host.state.players[proposal.seat]))
    mr_house_treasure_spent = (
        count_consumed_treasure_mana(consumed_lots) if capture_mr_house_treasure else 0
    )
    origin, mana_source_information, sacrificed_source_facts = _activation_source_and_mana_information(
        host, proposal, program, source, ability, response, source_logical_object_id, paid_objects, special_cost_context,
    )
    if cycling_snapshot is not None:
        moved = _cycling_discard(host, cycling_snapshot[0])
        cycling_snapshot = _PaidCycling(cycling_snapshot, moved.logical_object_id, moved.zone)
    retain_committed_self_activation_form(source, linked_exile_context)
    record_planeswalker_loyalty_payment(host, proposal.seat, loyalty_payment)
    from ...transmute import finalize_transmute_discard
    finalize_transmute_discard(host, source, transmute_context)
    source_activation_context = {**transmute_context, **sacrificed_source_facts, **linked_life} or None
    if program is not None and any(
        effect.get("op") == ENCORE_EFFECT_OPERATION
        for effect in program.effects
    ):
        from ...token_creation import token_copy_snapshot

        source_activation_context = {
            "encore_source_zone": source.zone,
            "encore_copy_snapshot": token_copy_snapshot(host, source),
        }
        if any(effect.get('op')==ENCORE_EFFECT_OPERATION and ENCORE_COPY_IDENTITY_FIELD in effect
                for effect in program.effects):
            source_activation_context[ENCORE_COPY_IDENTITY_CONTEXT]=source.logical_object_id
        else:
            source_logical_object_id=source.logical_object_id
    from ...attachment_references import attachment_information_capabilities, ATTACHMENT_INFORMATION_VERSION
    if attachment_snapshot is not None and attachment_information_capabilities(attachment_effects):
        source_activation_context={**(source_activation_context or {}),ATTACHMENT_INFORMATION_VERSION:1}
    if attachment_controller_context:
        source_activation_context={**(source_activation_context or {}),**attachment_controller_context}
    if program is not None and source.attached_to:
        from ...semantic_runtime.tokens_counters_08_runtime import PLASMA_CASTER_COIN_OP, PLASMA_CASTER_EQUIPPED_CONTEXT
        if any(e.get("op") == PLASMA_CASTER_COIN_OP for e in getattr(program, "effects", ())):
            eq_card = host.state.cards.get(source.attached_to)
            if eq_card is not None:
                source_activation_context = {
                    **(source_activation_context or {}),
                    PLASMA_CASTER_EQUIPPED_CONTEXT: {
                        "ref": eq_card.ref,
                        "object_id": eq_card.object_id,
                        "logical_object_id": eq_card.logical_object_id,
                    },
                }
    if capture_mr_house_treasure:
        source_activation_context = {
            **(source_activation_context or {}),
            MR_HOUSE_TREASURE_MANA_CONTEXT: mr_house_treasure_spent,
        }
    if source_owner_context or linked_exile_context or linked_count_context:
        source_activation_context = {
            **(source_activation_context or {}), **source_owner_context, **linked_exile_context, **linked_count_context,
        }
    from ..named_card_copy import capture_named_copy_history

    named_copy_history = capture_named_copy_history(program, source)
    if named_copy_history:
        source_activation_context = {**(source_activation_context or {}), **named_copy_history}
    if designation_information is not None:
        source_activation_context={**(source_activation_context or {}),DESIGNATION_INFORMATION_FIELD:designation_information}
    if ability.mana_ability:
        complete_mana_activation(
            host,
            producer_ref=producer_ref,
            previous_activation=previous_activation,
            captured_spending_rule=spending_rule,
            producer_identity=(source.object_id, source_logical_object_id),
            seat=proposal.seat,
            source=source,
            ability=ability,
            response=response,
            origin=origin,
            paid_objects=paid_objects,
            payment_activations=activations,
            source_was_snow="snow" in mana_supertypes,
            source_was_treasure=source_was_treasure,
            source_information=mana_source_information or chosen_source_information or artifact_hand_selection_for_commit(proposal, ability),
            mana_payment=spent,
            trigger_source=trigger_source, creature_activation=creature_activation,
            spent_lots=consumed_lots,
        )
        return True
    item = _activation_stack_item(
        host,
        proposal,
        source,
        source_logical_object_id,
        ability,
        response,
        paid_objects,
        attachment_snapshot,
        special_cost_context,
        source_activation_context, announcement=announcement,
    )
    item.context.update(mana_origin)
    record_committed_equip_activation(host, proposal.seat, source, original, source_logical_object_id)
    begin_ninjutsu_reveal(host, source, item)
    if duration_tracked:
        item.context["control_duration_snapshot"] = duration_snapshot.to_dict() if duration_snapshot is not None else None
    current_payment = _StackPayment.capture(item)
    _publish_activation_stack_placement(
        host, proposal, source, ability, item, append=announcement is None,
        targets_announced=initial_targets_announced,
    )
    _log_committed_activation(host, proposal, source, item, ability, origin=origin,
        spent=spent, activations=activations, paid_objects=paid_objects, mana_option=mana_option)
    _dispatch_completed_activation_triggers(host, proposal, item, program, ability, cycling_snapshot, creature_activation)
    if ability.waterbend is not None:
        from ..waterbend_payments import dispatch_waterbend_occurrence
        from ...waterbend import WaterbendPayment
        dispatch_waterbend_occurrence(host,proposal.seat,WaterbendPayment.from_dict(thaw_json(proposal.details)['waterbend_payment']),source_ref=source.ref,reason='Waterbend activation cost')
    try:
        _StackPayment.validate_stack(host.state.stack, prior_payments, current_payment)
    except CastProposalError as exc:
        raise ActivationProposalError(
            "Stack payment changed during activation", reason="stale_activation_mana_cost"
        ) from exc
    return False


__all__ = ["ActivationCommitHost", "commit_activation"]
