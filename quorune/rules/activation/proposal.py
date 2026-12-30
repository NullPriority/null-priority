from __future__ import annotations

from ...target_source import ability_targeting_source

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Protocol, Sequence

from ...abilities import ActivatedAbility, choose_ability
from ...activation_condition_model import public_activation_program_timing
from ...announced_damage import announced_allocation_details
from .pricing import (
    payable_activation_mana_options,
    select_activation_mana_option,
)
from ...creature_power_damage import (
    capture_creature_power_damage_source_lki,
    creature_power_damage_needs_source_lki,
    creature_power_damage_source_available,
    CREATURE_POWER_DAMAGE_LKI_CONTEXT,
)
from ...activation_x import announced_artifact_tap_choice
from ...errors import GameRuleError
from ...replacement.immutable import thaw_value
from ...station import station_cost_choice
from ...targets import available_modes
from ..action_proposals import ActionOffer, ActivationProposal, freeze_json, thaw_json
from ..modal_selection import canonical_modes
from ..random_activation_target import choose_random_activated_target, has_random_activation_target
from .model import (
    ActivationProposalError,
    ActivationProposalRequest,
    ActivationProposalResult,
)
from .offer_payload import activation_offer_cost_hint
from .query import activation_actor_allowed, activation_source_allowed
from .equip_permissions import (
    EQUIP_PAYMENT_FIELD, EQUIP_PAYMENT_OPTIONS, PRINTED_EQUIP_PAYMENT, ZERO_EQUIP_PAYMENT,
    equip_instant_timing, selected_equip_price, zero_equip_price,
)


if TYPE_CHECKING:
    from ..activation_costs import FixedTapCostPlan


class ActivationProposalHost(Protocol):
    state: Any
    semantics: Any

    def _check_priority(self, seat: str) -> None: ...

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str],
        controlled_only: bool = False,
        owned_only: bool = False,
    ) -> Any: ...

    def _activated_abilities(self, card: Any) -> tuple[ActivatedAbility, ...]: ...

    def _ability_availability(
        self, seat: str, source: Any, ability: ActivatedAbility
    ) -> tuple[str, str | None]: ...

    def _sorcery_timing(self, seat: str) -> None: ...

    def _semantic_key_for_ability(
        self, source: Any, ability: ActivatedAbility
    ) -> str: ...

    def _normalize_target_submission(self, value: Any) -> Any: ...

    def _validate_semantic_targets(
        self,
        seat: str,
        program: Any,
        submission: Any,
        *,
        modes: list[str],
        source_ref: str,
        acting_source: Any = None,
        target_schema: Mapping[str, Any] | None = None,
        announcing_targets: bool = False,
        record_optimization: bool = True,
    ) -> tuple[list[str], Any]: ...

    def _target_snapshot(self, ref: str) -> Mapping[str, Any]: ...

    def _fetch_context(
        self, seat: str, ability: ActivatedAbility, response: Mapping[str, Any], *, program: Any = None,
    ) -> dict[str, Any]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _may_activate_creature_as_haste(self, seat: str, source: Any) -> bool: ...

    def _legendary_creatures_controlled(self, seat: str) -> int: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _public_target_schema(
        self,
        seat: str,
        schema: Mapping[str, Any],
        *,
        source_ref: str,
        acting_source: Any = None,
        announcing_targets: bool = False,
    ) -> Mapping[str, Any] | None: ...

    def _crew_threshold(self, ability: ActivatedAbility) -> int | None: ...

    def _crew_candidates(self, seat: str, source: Any) -> list[Any]: ...

    def _mana_modes_for_ability(
        self, seat: str, source: Any, ability: ActivatedAbility
    ) -> list[Any]: ...

    def display_name(self, object_id: str) -> str: ...


def _resolve_activation_source(
    host: ActivationProposalHost, request: ActivationProposalRequest
) -> Any:
    source = host._resolve_object(
        request.actor,
        request.source_ref,
        zones=set(request.zones),
        controlled_only=False,
        owned_only=False,
    )
    if source.zone != "battlefield" and source.owner != request.actor:
        raise ActivationProposalError(
            "You do not own that nonbattlefield ability source",
            reason="wrong_owner",
        )
    return source


def unique_activation_instance(abilities, ability_id):
    """Never spend a shared usage key for indistinguishable grant instances."""
    matches = [a for a in abilities if a.ability_id == ability_id]
    if len(matches) > 1:
        raise ActivationProposalError("Ambiguous activation instance", reason="ambiguous_ability")
    return matches[0] if matches else None


def _select_ability(
    host: ActivationProposalHost,
    source: Any,
    selector: str | int | None,
    *,
    actor: str,
    catalog: tuple[ActivatedAbility, ...] | None = None,
) -> ActivatedAbility:
    # Usage keys are shared across actors. Commit sees the entire active zone.
    current = tuple(
        ability for ability in (host._activated_abilities(source) if catalog is None else catalog)
        if activation_source_allowed(host, source, ability)
    )
    abilities = tuple(
        ability for ability in current
        if activation_actor_allowed(host, actor, source, ability)
    )
    if not abilities and source.zone == "battlefield" and source.controller != actor:
        raise ActivationProposalError(
            "You do not control that ability source",
            reason="wrong_controller",
        )
    try:
        selected = choose_ability(abilities, selector)
    except ValueError as exc:
        raise ActivationProposalError(str(exc), reason="ability_selection") from exc
    return unique_activation_instance(current, selected.ability_id)


def activation_result_is_represented(host, source, ability):
    """A structural cost catalogue never stands in for an executable result."""
    from .resolution import is_builtin_activation_semantic
    key = host._semantic_key_for_ability(source, ability)
    return (ability.mana_ability or host.semantics.get(key) is not None
        or is_builtin_activation_semantic(key) or host._crew_threshold(ability) is not None
        or station_cost_choice(ability) is not None or bool(ability.library_search_types))


def _payable_activation_price(host, seat, source, ability, priced_ability=None):
    if priced_ability is None or priced_ability is ability:
        return host._ability_availability(seat, source, ability)
    from .availability import activation_availability

    return activation_availability(host, seat, source, ability, priced_ability=priced_ability)


def validate_activation_price(source, ability: ActivatedAbility) -> None:
    """Revalidate the compiled declaration before payment, including zero-mana paths."""
    from ..activation_costs import valid_craft_route
    if not valid_craft_route(ability, source):
        raise ActivationProposalError("Invalid craft route", status="unresolved", reason="invalid_craft_route")
    if not isinstance(ability.cost_text, str) or not ability.cost_text.strip():
        raise ActivationProposalError(
            "Missing activation price", status="unpayable", reason="missing_activation_price",
        )
    if not ability.compiled_cost:
        detail = list(ability.complex_symbols) + list(ability.uncompiled_costs)
        raise ActivationProposalError(
            f"Cost for {source.printed_name} {ability.ability_id} is not compiled: {detail}. Request a rules/cost semantic rather than declaring the cost as a pilot.",
            status="unresolved",
            reason="uncompiled_cost",
        )


def _validate_activation_cost_contract(
    host: ActivationProposalHost,
    request: ActivationProposalRequest,
    source: Any,
    ability: ActivatedAbility,
    *,
    priced_ability: ActivatedAbility | None = None,
) -> None:
    if not activation_source_allowed(host, source, ability):
        raise ActivationProposalError(
            f"{ability.ability_id} cannot be activated from {source.zone}",
            reason="source_zone",
        )
    validate_activation_price(source, ability)
    from ..storage_mana import charge_output_admitted

    if not charge_output_admitted(host, source, ability):
        raise ActivationProposalError("Unverified charge mana", status="unresolved", reason="charge_mana_unverified")
    from ...granted_activation_model import GRANTING_ATTACHMENT_PAYMENT_FIELD
    payment = ability.granting_attachment_payment
    program = host.semantics.get(host._semantic_key_for_ability(source, ability))
    try:
        public_timing = public_activation_program_timing(program)
    except ValueError as exc:
        raise ActivationProposalError(
            str(exc), status="unresolved", reason="unresolved_public_activation_permission",
        ) from exc
    if public_timing is not None and public_timing.opponents_only and request.actor == source.controller:
        raise ActivationProposalError(
            "Only an opponent of this permanent's controller may activate this ability",
            reason="opponents_only_activation",
        )
    if public_timing is not None and public_timing.has_step_window and not public_timing.permits_step(
        phase=host.state.phase, step=host.state.step,
        actor_is_active=request.actor == host.state.active_player,
    ):
        raise ActivationProposalError(
            "The current step does not allow this activation", reason="public_activation_step_window",
        )
    from .paid_characteristic_results import granted_paid_activation_price_matches
    if not granted_paid_activation_price_matches(program, ability):
        raise ActivationProposalError(
            'Granted paid creature result has a different effective activation price',
            status='unresolved', reason='unresolved_granted_paid_stat_price',
        )
    cost = program.cost_schema if program is not None else None
    declared = cost.get(GRANTING_ATTACHMENT_PAYMENT_FIELD) if isinstance(cost, Mapping) else None
    if payment is not None or declared is not None:
        if (payment is None or declared != {'kind': payment.kind.value} or program is None
                or not host.semantic_program_is_current_trusted(program)):
            raise ActivationProposalError('Granting Equipment payment requires its trusted activation body',
                                          status='unresolved', reason='untrusted_granting_equipment_payment')
    if host.state.config.semantic_policy == 'trusted_only' and not activation_result_is_represented(host, source, ability):
        raise ActivationProposalError('This ability has no compiled result semantics',
            status='unresolved', reason='unresolved_result_semantics')
    status, reason = _payable_activation_price(host, request.actor, source, ability, priced_ability)
    if status != "payable":
        raise ActivationProposalError(
            f"{source.printed_name} {ability.ability_id} is not currently payable"
            + (f": {reason}" if reason else ""),
            status=("unresolved" if status == "unresolved" else "unpayable"),
            reason=reason or "unpayable",
        )
    response = request.response()
    if host.state.config.strict_mana and any(
        key in response
        for key in ("mana_cost", "declared_cost", "costs", "cost_effects", "tap")
    ):
        raise ActivationProposalError(
            "Pilot-supplied activation costs are disabled in strict mode; select the Oracle ability and cost objects only.",
            reason="pilot_cost",
        )
    validate_activation_window(host, request.actor, source, ability)


def validate_activation_window(host, actor, source, ability):
    if ability.sorcery_speed and not equip_instant_timing(host, actor, source, ability):
        host._sorcery_timing(actor)


def validate_source_symbols(
    host: ActivationProposalHost,
    seat: str,
    source: Any,
    ability: ActivatedAbility,
) -> None:
    from .availability import source_symbol_availability

    blocked = source_symbol_availability(host, seat, source, ability)
    if not blocked:
        return
    _, reason = blocked
    message, code = {
        "summoning_sickness": (f"{source.ref} is summoning sick", "summoning_sickness"),
        "tap_cost_wrong_zone": ("Tap costs require a battlefield permanent", "tap_cost_unpayable"),
        "source_tapped": (f"{source.ref} is tapped", "tap_cost_unpayable"),
        "untap_cost_unavailable": (
            "Untap-symbol cost requires a tapped battlefield permanent", "untap_cost_unpayable",
        ),
        "untap_cost_prohibited": ("An absolute rule prohibits this untap cost", "untap_cost_prohibited"),
    }[reason]
    raise ActivationProposalError(message, status="unpayable", reason=code)


def _announced_modes(schema, modes):
    """Bind once before choosing targets, including the nonmodal case."""
    if modes and not available_modes(schema or {}):
        raise ActivationProposalError("This activation has no modes", reason="invalid_modes")
    try:
        return list(canonical_modes(schema or {}, modes, require_modes=bool(available_modes(schema or {}))))
    except ValueError as exc:
        raise ActivationProposalError(str(exc), reason="invalid_modes") from exc


def _activation_effect_context(
    host: ActivationProposalHost,
    source: Any,
    program: Any,
    target_schema: Mapping[str, Any] | None,
    targets: Sequence[str],
    response: Mapping[str, Any],
) -> dict[str, Any]:
    try:
        from ...announced_damage import DAMAGE_ALLOCATION_FIELD
        allocation = announced_allocation_details(target_schema, targets, response)
        if DAMAGE_ALLOCATION_FIELD in response and not allocation:
            raise ValueError("This activation does not divide damage")
    except ValueError as exc:
        raise ActivationProposalError(str(exc), reason="invalid_damage_allocation") from exc
    if program is None:
        return allocation
    source_lki = capture_creature_power_damage_source_lki(
        host,
        source,
        program.effects,
    )
    if creature_power_damage_needs_source_lki(program.effects) and source_lki is None:
        raise ActivationProposalError(
            "Creature-power damage source is unavailable",
            status="unavailable",
            reason="creature_power_source_unavailable",
        )
    from ...scalar_effect_amounts import scalar_source_context
    from ...token_copy_references import copy_source_context
    from ..stack_damage_sources import fixed_damage_source_context
    from ..token_creation_reflexive import REFLEXIVE_OTHER_COLOR_FIELD
    from ...reflexive_trigger_model import bound_reflexive_has_targets
    from ...target_source import BOUND_TARGETING_SOURCE_VERSION, TARGETING_SOURCE_CONTEXT, capture_targeting_source

    from ..nonland_discard_counters import CAPABILITY as NONLAND_DISCARD
    reflexive_target = {
        TARGETING_SOURCE_CONTEXT: capture_targeting_source(
            host, source, schema_version=BOUND_TARGETING_SOURCE_VERSION,
        ).to_dict(),
    } if (NONLAND_DISCARD in program.capability_dependencies or
          any(REFLEXIVE_OTHER_COLOR_FIELD in effect for effect in program.effects)
          and bound_reflexive_has_targets(program.effects)) else {}
    from ..narset_discard_reflexive import CAPABILITY as NARSET_DISCARD_CAPABILITY,child as narset_child
    narset_source = {}
    if NARSET_DISCARD_CAPABILITY in program.capability_dependencies:
        consequence=narset_child()
        narset_source = {TARGETING_SOURCE_CONTEXT:capture_targeting_source(
            host,source,schema_version=BOUND_TARGETING_SOURCE_VERSION).to_dict(),
            **fixed_damage_source_context(host,source,(consequence.effects,consequence.target_schema))}
    return (
        allocation | reflexive_target | narset_source
        | scalar_source_context(host, source, program.effects)
        | copy_source_context(host, source, program.effects)
        | fixed_damage_source_context(host, source, (program.effects, program.target_schema))
        | ({CREATURE_POWER_DAMAGE_LKI_CONTEXT: source_lki} if source_lki is not None else {})
    )


def _collect_activation_payment(host, actor, source, ability, response, targets, announced_x):
    """Collect the same announced mana and object choices for proposal and commit."""
    if ability.linked_exile_mana_value and "x" in response:
        raise ActivationProposalError("Only the linked card defines this activation's X")
    mana_option = None
    if ability.mana_cost_options:
        try:
            mana_option = select_activation_mana_option(
                host,
                actor,
                source,
                ability,
                response.get("cost_option"),
                targets=targets,
                announced_x=announced_x,
            )
        except ValueError as exc:
            raise ActivationProposalError(
                str(exc),
                status="unpayable",
                reason="activation_mana_cost_option",
            ) from exc
        requirements = dict(mana_option.requirements)
    else:
        from .x_costs import activation_requirements, validate_activation_x_payment
        requirements, announced_x = activation_requirements(host, actor, source, ability, response, targets=targets)
        from ..announced_artifact_sacrifice_return import has_announced_artifact_sacrifice
        if has_announced_artifact_sacrifice(ability):
            from .announced_artifact_payment import validate_announced_artifact_payment
            validate_announced_artifact_payment(host, actor, source, ability, response, requirements, announced_x)
        elif announced_x is not None and not announced_artifact_tap_choice(ability):
            try: validate_activation_x_payment(host,actor,source,ability,requirements)
            except ValueError as exc: raise ActivationProposalError(str(exc),status='unpayable',reason='activation_x_unpayable') from exc
        from ..casting.optional_life_costs import (
            BLACK_LIFE_ACTIVATION_OPTION_PREFIX, black_life_activation_options, select_black_life_activation_option,
        )
        requested_option = response.get("cost_option")
        if black_life_activation_options(host, actor, requirements) and (
            requested_option is None or (isinstance(requested_option, str) and requested_option.startswith(BLACK_LIFE_ACTIVATION_OPTION_PREFIX))
        ):
            try:
                mana_option = select_black_life_activation_option(
                    host, actor, source, ability, requirements, requested_option,
                    exclude_sources={source.object_id} if ability.tap_source else (),
                )
            except ValueError as exc:
                raise ActivationProposalError(
                    str(exc), status="unpayable", reason="activation_mana_cost_option",
                ) from exc
            requirements = dict(mana_option.requirements)
    waterbend_details={}
    from ..token_tap_mana import is_ability as is_token_tap_mana, plan as token_tap_plan
    if is_token_tap_mana(ability):
        try:waterbend_details['token_tap_mana_payment']=token_tap_plan(host,actor,source,response)
        except GameRuleError as exc:raise ActivationProposalError(str(exc),status='unpayable',reason='token_tap_mana_unpayable') from exc
    from ..exile_creature_value_mana import is_ability as is_exile_creature_mana, plan as exile_creature_mana_plan

    if is_exile_creature_mana(ability):
        try:
            waterbend_details["exile_creature_mana_payment"] = dict(exile_creature_mana_plan(host, actor, source, ability, response))
        except (GameRuleError, ValueError) as exc:
            raise ActivationProposalError(str(exc), status="unpayable", reason="creature_exile_mana_unpayable") from exc
    if not ability.mana_cost_options:
        from .pricing import activation_price_details
        waterbend_details.update(activation_price_details(host,actor,source,ability,response,targets=targets))
    if ability.waterbend is not None:
        from ..waterbend_payments import activation_waterbend_plan
        try:payment=activation_waterbend_plan(host,actor,source,ability,requirements,response,hint=False)
        except ValueError as exc:raise ActivationProposalError(str(exc),reason='stale_waterbend_payment') from exc
        if payment is None:raise ActivationProposalError('Waterbend payment is not payable',status='unpayable',reason='waterbend_unpayable')
        requirements,_,waterbend,_=payment;waterbend_details['waterbend_payment']=waterbend.to_dict()
    from .variable_colored_reveal import variable_colored_reveal_proposal_details
    from .announced_selected_zone_cost import announced_selected_zone_cost_details
    from .commander_identity_life import commander_identity_life_details
    from .fractional_life_cost import fractional_life_details

    details = {
        **waterbend_details,
        **variable_colored_reveal_proposal_details(host, actor, ability, announced_x, response),
        **announced_selected_zone_cost_details(host, actor, source, ability, announced_x, response),
        **commander_identity_life_details(host, actor, ability),
        **fractional_life_details(host, actor, ability),
    }
    if ability.loyalty_delta is not None:
        from .cost_modifiers import loyalty_quote
        details["loyalty_cost_delta"] = loyalty_quote(
            host, actor, source, ability, announced_x=announced_x,
        ).delta
    return requirements, announced_x, mana_option, details


def _validate_submitted_activation_offer(host, request, source, ability, response, *, random_target):
    """Resolve and verify the issued offer when the submission depends on it."""
    if random_target and response.get("targets"):
        raise ActivationProposalError(
            "This activation chooses its target at random", reason="random_target_override",
        )
    supplied_fingerprint = response.get("proposal_fingerprint")
    advertised = None
    if supplied_fingerprint or random_target:
        advertised = build_activation_offer(host, request.actor, source, ability)
    if supplied_fingerprint:
        expiry_revision = int(
            response.get(
                "expiry_revision",
                advertised.offer.expiry_revision if advertised.offer else -1,
            )
        )
        if (
            advertised.offer is None
            or host.state.revision not in {expiry_revision, expiry_revision + 1}
            or str(supplied_fingerprint)
            != replace(
                advertised.offer, expiry_revision=expiry_revision
            ).fingerprint
        ):
            raise ActivationProposalError(
                "The advertised activation proposal is stale",
                reason="stale_proposal",
            )
    return advertised



@dataclass(frozen=True, slots=True, kw_only=True)
class _BoundActivation(ActivationProposal):
    """Private commit guard. Keep submission and incarnation out of replay receipts."""

    incarnation: str = field(repr=False)
    request: ActivationProposalRequest = field(repr=False)
    delegated: ActivationProposalRequest | None = field(repr=False)
    selected: ActivatedAbility = field(repr=False)
    role: Any = field(default=None, repr=False)
    materials: tuple = field(default=(), repr=False)
    artifact_taps: FixedTapCostPlan | None = field(default=None, repr=False)
    seal: str = field(default="", repr=False)

    def announcement_hash(self, response):
        from ..action_proposals import _canonical_hash

        return _canonical_hash({
            "plan": self.to_dict(),
            # Merging joint answers loses chooser and answer boundaries.
            "role": None if self.role is None else {
                "checkpoint": self.role.checkpoint,
                "eligible": self.role.eligible,
                "opponent": self.role.opponent,
                "steps": self.role.steps,
                "answers": [thaw_json(value) for value in self.role.answers],
            },
            "submission": thaw_json(freeze_json(dict(response))),
            "bound_submission": self.delegated.response() if self.delegated is not None else None,
            "incarnation": self.incarnation,
            "materials": self.materials,
            **({"artifact_taps": [(c.object_ref, c.object_id, c.logical_object_id)
                                  for c in self.artifact_taps.selected]} if self.artifact_taps else {}),
            "selected": self.selected.to_dict() if isinstance(self.selected, ActivatedAbility) else None,
        })


def _bind_activation_role(host, request, source):
    """Read the scheduler once. Equal answers can come from different opponents."""
    from types import SimpleNamespace
    from ..casting.proposal import bind_announcement

    lookup = getattr(host, "pending_announcement", None)
    pending = lookup(request, source) if lookup is not None else None
    if pending is None:
        return request, None
    # Preserve the roster's shape for the shared validator. Converting a
    # malformed string to a tuple would turn it into plausible seat names.
    active = getattr(host, "active_seats", None)
    snapshot = SimpleNamespace(active_seats=active, pending_announcement=lambda *_: pending)
    return bind_announcement(snapshot, request, source, ActivationProposalError), pending[0]


def _check_bound_choices(host, source, request, delegated, *, role=...):
    current, live = _bind_activation_role(host, request, source)
    if role is not ... and role != live:
        raise ActivationProposalError("Activation chooser or checkpoint changed", reason="invalid_announcement")
    if (current is request) != (delegated is None) or (delegated is not None and current != delegated):
        raise ActivationProposalError("Delegated activation choices changed", reason="invalid_announcement")


def _validate_activation_variables(response, *, ability=None, submitted=None):
    from ...activation_x import has_unbound_cost_variable

    if has_unbound_cost_variable(response):
        raise ActivationProposalError("Unsupported activation variable", reason="unsupported_activation_variable")
    # Validate the declaration before X pricing. A fixed quote can use zero internally.
    if (ability is not None and ability.energy_payment and not ability.chooses_activation_x
            and ("x" in response or submitted is not None and "x" in submitted)):
        raise ActivationProposalError("A fixed energy activation cannot announce X", reason="invalid_activation_x")


def _activation_target_submission(
    host, request, source, ability, program, response, *, announced_x, random_target, advertised,
):
    """Bind X and modes before making any single-use random target choice."""
    target_schema = (
        thaw_value(ability.target_schema)
        if ability.target_schema is not None
        else getattr(program, "target_schema", None)
    )
    from .graveyard_copy import bind_activation_targets
    from ..verse_counter_upkeep_enchantment import bind_verse_counter_target_schema
    try:
        target_schema = bind_verse_counter_target_schema(source, program, target_schema)
        target_schema = bind_activation_targets(program, ability, target_schema, response, announced_x=announced_x,
            target_limit=len(host.state.cards)+len(host.state.players)+len(host.state.stack))
    except ValueError as exc:
        raise ActivationProposalError(str(exc), reason="invalid_announced_target_count") from exc
    raw_modes = response.get("modes", ())
    if ("modes" in response and (
        not isinstance(raw_modes, (tuple, list))
        or any(type(value) is not str or not value for value in raw_modes)
        or tuple(raw_modes) != request.modes
    )):
        raise ActivationProposalError("Malformed activation modes", reason="invalid_modes")
    selected_modes = _announced_modes(target_schema, request.modes)
    target_submission = response.get("targets")
    if random_target:
        if advertised.offer is None:
            raise ActivationProposalError(
                "Random activation has no available target or payment", status=advertised.status,
                reason=advertised.reason,
            )
        target_submission = [choose_random_activated_target(
            host, request.actor, source, ability, advertised.random_target_refs,
        )]
    return target_schema, selected_modes, target_submission


def _activation_targets(host, activator, program, source, target_schema, selected_modes,
                        target_submission, *, record_optimization):
    return host._validate_semantic_targets(
        activator,
        program,
        host._normalize_target_submission(target_submission),
        modes=list(selected_modes),
        acting_source=ability_targeting_source(host,source), source_ref=source.ref,
        target_schema=target_schema,
        announcing_targets=True,
        record_optimization=record_optimization,
    )


def _recheck_activation_targets(host, proposal, source, original, response):
    if not proposal.targets:
        return
    from ...selection.target_query import target_identity_matches_snapshot

    snapshots = thaw_json(proposal.target_snapshots)
    if any(not target_identity_matches_snapshot(host, ref, snapshots[ref]) for ref in proposal.targets):
        raise ActivationProposalError("Activation target changed objects", reason="stale_activation_target")
    program = host.semantics.get(host._semantic_key_for_ability(source, original))
    details = thaw_json(proposal.details)
    # Replay the original group submission. Never draw another random choice.
    submission = list(proposal.targets) if has_random_activation_target(program) else response.get("targets")
    try:
        targets, groups = _activation_targets(
            host, proposal.seat, program, source, details["target_schema_override"],
            details["selected_modes"], submission, record_optimization=False,
        )
    except (GameRuleError, ValueError) as exc:
        raise ActivationProposalError("Illegal activation targets", reason="stale_activation_target") from exc
    if tuple(targets) != proposal.targets or freeze_json(groups) != proposal.target_groups:
        raise ActivationProposalError("Activation targets changed", reason="stale_activation_target")


def validate_activation_announcement(proposal, source, response, *, host, original):
    if (not isinstance(proposal, _BoundActivation)
            or original != proposal.selected
            or source.logical_object_id != proposal.incarnation
            or proposal.seal != proposal.announcement_hash(response)):
        raise ActivationProposalError(
            "Activation source, choices or price changed after announcement",
            reason="stale_activation_announcement",
        )
    _check_bound_choices(host, source, proposal.request, proposal.delegated, role=proposal.role)
    from ..activation_costs import craft_materials

    bound = proposal.delegated.response() if proposal.delegated is not None else response
    _validate_activation_variables(bound, ability=original, submitted=response)
    _recheck_activation_targets(host, proposal, source, original, bound)
    if proposal.materials != craft_materials(host, proposal.request.actor, source, original, bound):
        raise ActivationProposalError("Craft materials changed", reason="stale_activation_announcement")


def build_activation_proposal(
    host: ActivationProposalHost,
    request: ActivationProposalRequest,
    *,
    record_optimization: bool = True,
) -> ActivationProposal:
    """Build an immutable activation plan, optionally counting target evaluation metrics."""

    from ...object_query import ObjectQueryError, require_attempting_player

    try:
        require_attempting_player(request.actor, host.state)
    except ObjectQueryError as exc:
        raise ActivationProposalError("Invalid attempting player", reason="invalid_actor") from exc
    host._check_priority(request.actor)
    submitted = request.response()
    if {"controller", "copied_from_stack", "effects"}.intersection(submitted):
        raise ActivationProposalError(
            "Activation controller, copy origin and effects are engine-owned",
            reason="reserved_activation_fields",
        )
    _validate_activation_variables(submitted)
    response = submitted
    if response.get("semantic_key") is not None:
        raise ActivationProposalError(
            "Pilots cannot select semantic program identifiers",
            reason="pilot_semantic_key",
        )
    source = _resolve_activation_source(host, request)
    initial_request = request
    request, role = _bind_activation_role(host, request, source)
    if request.actor != initial_request.actor:
        raise ActivationProposalError("Announcement changed player", reason="invalid_actor")
    response = request.response()
    ability = _select_ability(host, source, request.ability_selector, actor=request.actor)
    _validate_activation_variables(response, ability=ability, submitted=submitted)
    from ...object_query import contextual_you
    activator = contextual_you(source, attempting_player=request.actor)
    from ...activation_x import activation_x_binding
    try:
        binding = activation_x_binding(ability, response)
    except ValueError as exc:
        raise ActivationProposalError(str(exc), reason="invalid_activation_x") from exc
    announced_x = binding.value if binding is not None else None
    semantic_key = host._semantic_key_for_ability(source, ability)
    program = host.semantics.get(semantic_key)
    from ...fixed_top_exile import DISTINCT_LANDS_CAPABILITY
    from ...library_order_model import fixed_shuffle_effect

    if (program is not None and not ability.chooses_activation_x
            and ("x" in submitted or "x" in response)
            and tuple(program.effects) == (fixed_shuffle_effect(),)):
        raise ActivationProposalError("A fixed library shuffle cannot announce X", reason="invalid_activation_x")
    if (program is not None and DISTINCT_LANDS_CAPABILITY in program.capability_dependencies
            and any(key in data for data in (submitted, response) for key in ("x", "count", "discard_cards"))):
        raise ActivationProposalError("This activation counts lands at resolution", reason="invalid_activation_x")
    random_target = has_random_activation_target(program)
    advertised = _validate_submitted_activation_offer(
        host, request, source, ability, response, random_target=random_target,
    )
    priced_ability, alternative_price = _activation_alternative_price(host, request, source, ability, response)
    _validate_activation_cost_contract(host, request, source, ability, priced_ability=priced_ability)
    validate_source_symbols(host, request.actor, source, priced_ability)
    target_schema, selected_modes, target_submission = _activation_target_submission(
        host, request, source, ability, program, response,
        announced_x=announced_x, random_target=random_target, advertised=advertised,
    )
    targets, target_groups = _activation_targets(
        host, activator, program, source, target_schema, selected_modes, target_submission,
        record_optimization=record_optimization,
    )
    from ..matching_discard_counter import bound_target, is_matching_counter, validate_pair

    matching_price = None
    if is_matching_counter(program):
        matching_price = validate_pair(host, request.actor, priced_ability, targets, response)
        target_schema = bound_target(matching_price["value"])
    effective_target_schema = (
        target_schema
        if target_schema is not None
        else getattr(program, "target_schema", None)
    )
    snapshots = {ref: host._target_snapshot(ref) for ref in targets}
    context = host._fetch_context(activator, ability, response, program=program)
    context.update(_activation_effect_context(host, source, program, effective_target_schema, targets, response))
    requirements, priced_x, mana_option, price_details = _collect_activation_payment(
        host, request.actor, source, priced_ability, response, tuple(targets), announced_x,
    )
    if ((binding is None and priced_x is not None)
            or (binding is not None and not binding.matches(priced_x))):
        raise ActivationProposalError("Activation pricing changed X", reason="invalid_activation_x")
    from ..hand_artifact_mana import artifact_hand_activation_details
    try:
        artifact_hand_details = artifact_hand_activation_details(host, request.actor, source, ability, response)
    except GameRuleError as exc:
        raise ActivationProposalError(str(exc), reason="invalid_artifact_hand_mana_selection") from exc
    from ..activation_costs import craft_materials

    artifact_taps = None
    if announced_artifact_tap_choice(priced_ability):
        from .announced_artifact_payment import quote_announced_artifact_taps

        try:
            artifact_taps = quote_announced_artifact_taps(
                host, request.actor, source, priced_ability, response, requirements, priced_x,
            )
        except ValueError as exc:
            raise ActivationProposalError(str(exc), reason="tap_cost_unpayable") from exc
    proposal = _BoundActivation(
        artifact_taps=artifact_taps,
        role=role,
        materials=craft_materials(host, request.actor, source, ability, response),
        incarnation=source.logical_object_id,
        request=initial_request,
        delegated=request if request is not initial_request else None,
        selected=ability,
        seat=activator,
        source_ref=source.ref,
        source_object_id=source.object_id,
        source_zone=source.zone,
        ability_id=ability.ability_id,
        semantic_key=(
            "builtin:fetch_land"
            if context.get("builtin") == "fetch_land"
            else semantic_key
        ),
        mana_ability=ability.mana_ability,
        requirements=freeze_json(requirements),
        targets=tuple(targets),
        target_groups=freeze_json(target_groups),
        target_snapshots=freeze_json(snapshots),
        details=freeze_json(
            {
                "selected_modes": selected_modes,
                "target_schema_override": target_schema,
                "builtin_context": context,
                **({'announced_x':announced_x} if announced_x is not None else {}),
                **price_details,
                **({"matching_discard_price": matching_price} if matching_price is not None else {}),
                **alternative_price,
                **artifact_hand_details,
                **(
                    {
                        "mana_cost_option": mana_option.to_dict(),
                    }
                    if mana_option is not None
                    else {}
                ),
            }
        ),
    )
    return replace(proposal, seal=proposal.announcement_hash(submitted))


def _activation_mana_option_label(option: Any) -> str:
    parts = []
    generic = int(option.requirements.get("GENERIC", 0))
    mana = (f"{{{generic}}}" if generic else "") + "".join(
        f"{{{color}}}" * int(option.requirements.get(color, 0))
        for color in "WUBRGC"
    )
    if mana:
        parts.append(mana)
    if option.life_payment:
        parts.append(f"{option.life_payment} life")
    if option.snow_payment:
        parts.append(f"{option.snow_payment} snow mana")
    return "Pay " + ", ".join(parts)


def _activation_choice_schema(host, seat, source, ability, hint):
    choices = _activation_intrinsic_choice_schema(host, seat, source, ability, hint)
    if not (hint.get("m") or hint.get("mana_options") or ability.chooses_activation_x):
        return choices
    from ...mana_restrictions import (
        ability_has_c_if_relevant, ability_has_x_if_relevant, ability_mana_spend_context,
        ability_source_colors_if_relevant,
    )
    from ..hand_artifact_mana import artifact_hand_mana_payment_fields

    cost_type = str(host._effective_card_data(source).get("type_line") or "")
    from ..class_level_restricted_mana import class_level_context
    base_context = ability_mana_spend_context(
        cost_type, source_zone=source.zone, activation_id=ability.ability_id, payer=seat,
        source_colors=ability_source_colors_if_relevant(host, seat, source),
        has_x=ability_has_x_if_relevant(host, seat, ability),
        has_c=ability_has_c_if_relevant(host, seat, ability),
    )
    fields = artifact_hand_mana_payment_fields(
        host, seat, spend_context=class_level_context(host,source,ability,base_context),
        exclude_sources={source.object_id} if ability.tap_source or ability.untap_source else set(),
    )
    return {**(choices or {}), **fields} if fields else choices


def _activation_intrinsic_choice_schema(
    host: ActivationProposalHost,
    seat: str,
    source: Any,
    ability: ActivatedAbility,
    hint: Mapping[str, Any],
) -> dict[str, Any] | None:
    from ..exile_creature_value_mana import is_ability as is_exile_creature_mana, offer as exile_creature_mana_offer

    if is_exile_creature_mana(ability):
        return exile_creature_mana_offer(host, seat, source, ability)
    from .. import artifact_model_activation as model
    if model.kind(ability) == "paid":
        sacrifices, exile = hint["choose_cost"]
        return {"cost_objects": {
            "type": "object_ref_array", "label": "Two artifact tokens, then one graveyard card",
            "legal_refs": [*sacrifices["legal_refs"], *exile["legal_refs"]],
            "minimum": 3, "maximum": 3, "distinct": True,
        }}
    from ..paid_x_combination_mana import COLORS as PAID_X_COLORS, is_ability as is_paid_x_mana
    if is_paid_x_mana(ability):
        return {"mana_output": {"type": "mana_bundle", "label": "Distribute X mana",
                                "count_parameter": "x",
                                "allowed_colors": list(PAID_X_COLORS), "single_color": False}}
    from ..storage_mana import colors as storage_colors
    if pair := storage_colors(ability):
        if len(pair) == 1:
            # The announced counter count fixes both amount and color.
            return None
        return {"mana_output": {"type": "mana_bundle", "label": "Distribute X mana",
                                "count_parameter": "x",
                                "allowed_colors": list(pair), "single_color": False}}
    from ..selected_counter_costs import selected_counter_cost_choice_schema
    from ...artifact_hand_mana_model import ARTIFACT_HAND_MANA_REVEAL_FIELD, is_artifact_hand_mana
    if is_artifact_hand_mana(ability):
        from ..hand_artifact_mana import artifact_hand_mana_choice
        return {ARTIFACT_HAND_MANA_REVEAL_FIELD: artifact_hand_mana_choice(host, seat)}
    from ...paid_activation_card_types import has_bounded_sacrifice
    if has_bounded_sacrifice(ability):
        from .bounded_type_sacrifice import bounded_sacrifice_choice
        return bounded_sacrifice_choice(host, seat)
    from ..linked_vehicle_token import COUNT as VEHICLE_COMPONENT_COUNT, has_vehicle_component_cost

    if has_vehicle_component_cost(ability):
        choice, = hint["choose_cost"]
        return {"cost_cards": {
            "type": "object_ref_array",
            "label": "Exile four other artifact creatures and/or Vehicles you control",
            "legal_refs": choice["legal_refs"], "distinct": True,
            "minimum": VEHICLE_COMPONENT_COUNT, "maximum": VEHICLE_COMPONENT_COUNT,
        }}
    from ..forage import forage_choice_schema, has_forage_cost

    forage = has_forage_cost(ability)
    if forage:
        cost_choice = forage_choice_schema(host, seat)
        if cost_choice is None or not ability.mana_ability:
            return cost_choice
    else:
        counter_choice = selected_counter_cost_choice_schema(ability, hint, host=host, actor=seat, source=source)
        from .source_counter_choices import source_counter_cost_choice_schema

        cost_choice = counter_choice if counter_choice is not None else source_counter_cost_choice_schema(source, ability)
    from ..token_tap_mana import is_ability as is_token_tap_mana, offer as token_tap_mana_offer
    if is_token_tap_mana(ability):return token_tap_mana_offer(host,seat,source)
    if ability.mana_ability:
        from ...triggered_mana import triggered_mana_offer_schema
        from ...triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD
        from ...mana_ability_runtime import LAND_MANA_REPLACEMENT_OUTPUT, land_mana_replacement_choice_schema

        replacement_choice = land_mana_replacement_choice_schema(host, seat, source, ability)
        if replacement_choice is not None:
            cost_choice = {**(cost_choice or {}), LAND_MANA_REPLACEMENT_OUTPUT: replacement_choice}

        triggered_choice = triggered_mana_offer_schema(host, seat, source, ability)
        if triggered_choice is not None:
            return {**(cost_choice or {}), TRIGGERED_MANA_OPTION_FIELD: triggered_choice}
    if cost_choice is not None and not forage and (
        not ability.mana_ability or "land_mana_replacement_output" not in cost_choice
    ):
        return cost_choice
    if ability.mana_ability:
        from ...public_quantity_mana_runtime import public_quantity_mana_choice_schema
        quantity_choice = public_quantity_mana_choice_schema(host, seat, source, ability)
        if quantity_choice is not None:
            return {**(cost_choice or {}), **quantity_choice} if replacement_choice is not None else quantity_choice
        modes = host._mana_modes_for_ability(seat, source, ability)
        if len(modes) > 1:
            return {
                **(cost_choice or {}),
                "mana_output": {
                    "type": "mana_bundle",
                    "label": "Mana to add",
                    "options": [
                        {
                            "value": {
                                key: amount
                                for key, amount in mode.bundle.items()
                                if amount
                            },
                            "label": "Add "
                            + "".join(
                                f"{{{key}}}" * amount
                                for key, amount in mode.bundle.items()
                                if amount
                            ),
                        }
                        for mode in modes
                    ],
                }
            }
        if cost_choice is not None:
            return cost_choice
    if hint.get("search_types"):
        return {
            "resolution_time": True,
            "search_types": list(hint["search_types"]),
        }
    return None


def _creature_power_damage_offer_result(
    host: ActivationProposalHost,
    source: Any,
    program: Any,
) -> ActivationProposalResult | None:
    if program is None or creature_power_damage_source_available(
        host,
        source,
        program.effects,
    ):
        return None
    return ActivationProposalResult(
        "unavailable",
        "creature_power_source_unavailable",
    )


def _activation_announced_cost_choices(host, seat, source, selected, hint, public_schema, choice_schema):
    """Attach announced X and its bound object-cost choices to one quoted activation."""
    if selected.chooses_activation_x:
        from .graveyard_copy import announced_activation_choice

        x_choice = announced_activation_choice(public_schema)
        from ..storage_mana import colors as storage_colors
        if storage_colors(selected):
            from ..activation_counter_cost import named_counter_x

            x_choice["maximum"] = named_counter_x(source, selected.source_counter_removal_cost)
        from ...activation_x import activation_x_minimum
        # A target can require a larger payment than the printed lower bound.
        minimum = max(x_choice["minimum"], activation_x_minimum(selected))
        x_choice.update(minimum=minimum, default=minimum)
        if selected.loyalty_x:
            from .cost_modifiers import loyalty_quote
            ceiling = source.counters.get("loyalty", 0) + loyalty_quote(host, seat, source, selected).delta
            x_choice["maximum"] = min(ceiling, x_choice.get("maximum", ceiling))
        choice_schema = {**(choice_schema or {}), "x": x_choice}
        from .announced_selected_zone_cost import variable_object_activation_offer

        choice_schema.update(variable_object_activation_offer(
            host, seat, selected, hint, choice_schema["x"], source=source,
            targets=(public_schema or {}).get("legal_refs", ()),
        ))
    from ..announced_artifact_sacrifice_return import has_announced_artifact_sacrifice

    if has_announced_artifact_sacrifice(selected):
        choice, = hint["choose_cost"]
        maximum = choice_schema["x"]["maximum"]
        minimum = choice_schema["x"]["minimum"]
        choice.update(minimum=minimum, maximum=maximum)
        choice_schema["cost_cards"] = {
            "type": "object_ref_array", "legal_refs": choice["legal_refs"], "zone": "battlefield",
            "minimum": minimum, "maximum": maximum, "distinct": True,
            "count_parameter": "x", "label": "Sacrifice X artifacts you control",
        }
    return choice_schema


def _resolve_offer_target_and_cost_schemas(
    host: ActivationProposalHost,
    seat: str,
    source: Any,
    selected: ActivatedAbility,
    program: Any,
    offer_price: ActivatedAbility,
):
    target_schema = (
        thaw_value(selected.target_schema)
        if selected.target_schema is not None
        else program.target_schema if program is not None else None
    )
    unbound_target_schema = target_schema
    from ...activation_x import bind_activation_target_cardinality
    from ..verse_counter_upkeep_enchantment import bind_verse_counter_target_schema
    try:
        target_schema = bind_verse_counter_target_schema(source, program, target_schema)
        target_schema = bind_activation_target_cardinality(selected, target_schema, {}, hint=True,
            target_limit=len(host.state.cards)+len(host.state.players)+len(host.state.stack))
    except ValueError:
        return ActivationProposalResult("unavailable", "invalid_announced_target_count")
    public_schema = None
    if target_schema is not None:
        from .graveyard_copy import activation_public_targets

        public_schema = activation_public_targets(host, seat, source, selected, program, target_schema)
        if public_schema is None:
            return ActivationProposalResult("unavailable", "mandatory_target_unavailable")
    cost_hint = activation_offer_cost_hint(host, seat, source, offer_price, selected=selected)
    if cost_hint is None:
        return ActivationProposalResult('unpayable', 'granting_equipment_payment_unpayable')
    hint, attachment_label = cost_hint
    from ..matching_discard_counter import available_pairs, is_matching_counter

    pairs = None
    if is_matching_counter(program):
        from ...selection.target_validation import public_target_schema_for_witnesses

        choice, = hint["choose_cost"]
        pairs = available_pairs(host, seat, choice["legal_refs"], public_schema["legal_refs"])
        if not pairs:
            return ActivationProposalResult("unpayable", "matching_discard_target_unavailable")
        group, = public_schema["groups"]
        public_schema = public_target_schema_for_witnesses(
            public_schema, ({"targets": {group["id"]: [ref]}} for ref in pairs),
        )
        eligible = {ref for refs in pairs.values() for ref in refs}
        choice["legal_refs"] = [ref for ref in choice["legal_refs"] if ref in eligible]
    return unbound_target_schema, public_schema, hint, attachment_label, pairs


def _populate_offer_cost_options(
    host: ActivationProposalHost,
    seat: str,
    source: Any,
    offer_price: ActivatedAbility,
    payload: dict[str, Any],
) -> None:
    if offer_price.mana_cost_options:
        payload["cost_options"] = [
            {
                **option.to_dict(),
                "label": _activation_mana_option_label(option),
            }
            for option in payable_activation_mana_options(
                host,
                seat,
                source,
                offer_price,
            )
        ]
        return
    from ..casting.optional_life_costs import payable_black_life_activation_options
    from .x_costs import activation_requirements

    try:
        requirements, _ = activation_requirements(host, seat, source, offer_price)
        black_options = payable_black_life_activation_options(
            host, seat, source, offer_price, requirements,
            exclude_sources={source.object_id} if offer_price.tap_source else (),
        )
    except ValueError:
        black_options = ()
    if black_options:
        payload["cost_options"] = [
            {**option.to_dict(), "label": _activation_mana_option_label(option)}
            for option in black_options
        ]


def _build_offer_choice_schema(
    host: ActivationProposalHost,
    seat: str,
    source: Any,
    selected: ActivatedAbility,
    offer_price: ActivatedAbility,
    hint: Mapping[str, Any],
    public_schema: Mapping[str, Any] | None,
    pairs: Mapping[str, Any] | None,
) -> dict[str, Any] | None | ActivationProposalResult:
    choice_schema = _activation_choice_schema(
        host, seat, source, offer_price, hint
    )
    if selected.waterbend is not None:
        from ..waterbend_payments import activation_waterbend_plan
        from .x_costs import activation_requirements
        requirements,_=activation_requirements(host,seat,source,selected)
        payment=activation_waterbend_plan(host,seat,source,selected,requirements,{},hint=True)
        if payment is None:return ActivationProposalResult('unpayable','waterbend_unpayable')
        choice_schema={**(choice_schema or {}),**payment[3]}
    choice_schema = _activation_announced_cost_choices(
        host, seat, source, selected, hint, public_schema, choice_schema,
    )
    if not offer_price.mana_cost_options:
        from .pricing import activation_price_choice_schema
        price_choices=activation_price_choice_schema(host,seat,source,offer_price)
        if price_choices:choice_schema={**(choice_schema or {}),**price_choices}
    if pairs is not None:
        choice_schema = {**(choice_schema or {}), "cost_cards": {
            "type": "object_ref_array", "zone": "hand", "minimum": 1, "maximum": 1,
            "distinct": True, "legal_refs": hint["choose_cost"][0]["legal_refs"],
            "label": "Discard a card with the target spell's mana value",
            "legal_refs_by_target": pairs,
        }}
    return choice_schema


def _build_priced_activation_offer(
    host: ActivationProposalHost,
    seat: str,
    source: Any,
    ability: ActivatedAbility,
    *,
    priced_ability: ActivatedAbility | None = None,
    catalog: tuple[ActivatedAbility, ...] | None = None,
) -> ActivationProposalResult:
    """Advertise one activation at the selected quotation."""

    request = ActivationProposalRequest(
        actor=seat,
        source_ref=source.ref,
        zones=(source.zone,),
        ability_selector=ability.ability_id,
    )
    try:
        resolved = _resolve_activation_source(host, request)
        selected = _select_ability(
            host, resolved, request.ability_selector, actor=seat,
            catalog=catalog if resolved is source and type(catalog) is tuple else None,
        )
        if selected != ability:
            raise ActivationProposalError("Activation offer changed", reason="stale_ability")
        offer_price = priced_ability or selected
        _validate_activation_cost_contract(host, request, resolved, selected, priced_ability=offer_price)
        validate_source_symbols(host, request.actor, resolved, offer_price)
    except ActivationProposalError as exc:
        return ActivationProposalResult(exc.status, exc.reason)
    semantic_key = host._semantic_key_for_ability(source, selected)
    program = host.semantics.get(semantic_key)
    random_target = has_random_activation_target(program)
    if (
        program is not None
        and (random_target or host.state.config.semantic_policy == "trusted_only")
        and not host.semantic_program_is_current_trusted(program)
    ):
        return ActivationProposalResult("unresolved", "semantic_policy_requires_trusted")
    unavailable = _creature_power_damage_offer_result(host, source, program)
    if unavailable is not None:
        return unavailable
    resolved_schemas = _resolve_offer_target_and_cost_schemas(
        host, seat, source, selected, program, offer_price,
    )
    if isinstance(resolved_schemas, ActivationProposalResult):
        return resolved_schemas
    unbound_target_schema, public_schema, hint, attachment_label, pairs = resolved_schemas
    random_refs = tuple(public_schema["legal_refs"]) if random_target and public_schema else ()
    from .pricing import activation_priced_offer_payload
    try:
        payload, public_schema = activation_priced_offer_payload(host, seat, source, offer_price, hint, public_schema, program=program)
    except ValueError:
        if not random_target:
            raise
        return ActivationProposalResult("unpayable", "random_activation_payment_unavailable")
    _populate_offer_cost_options(host, seat, source, offer_price, payload)
    if selected.mana_ability:
        payload["mana_ability"] = True
        from ...mana_undo import mana_tag_for_ability

        payload["mana_tag"] = mana_tag_for_ability(selected, state=host.state)
    choice_schema = _build_offer_choice_schema(
        host, seat, source, selected, offer_price, hint, public_schema, pairs,
    )
    if isinstance(choice_schema, ActivationProposalResult):
        return choice_schema
    if choice_schema is not None:
        payload["choice_schema"] = choice_schema
    if public_schema is not None:
        if isinstance(unbound_target_schema, Mapping) and 'count_parameter' in unbound_target_schema:
            from ...target_cardinality import link_announced_public_bounds
            public_schema = link_announced_public_bounds(public_schema, unbound_target_schema['count_parameter'])
        if not random_target:
            payload["target_schema"] = public_schema
    offer = ActionOffer(
        action_id=f"activate:{source.ref}:{selected.ability_id}",
        action="activate",
        seat=seat,
        label=f"{host.display_name(source.object_id)} — {selected.effect_text}{attachment_label}",
        expiry_revision=host.state.revision,
        payload=freeze_json(payload),
    )
    return ActivationProposalResult("payable", "payable", offer=offer, random_target_refs=random_refs)


def build_activation_offer(host, seat, source, ability, *, _catalog=None):
    """Advertise the printed price and, when payable, the first Equip alternative."""
    from ...object_query import ObjectQueryError, require_attempting_player

    try:
        require_attempting_player(seat, host.state)
    except ObjectQueryError:
        return ActivationProposalResult("unavailable", "invalid_actor")
    printed = _build_priced_activation_offer(host, seat, source, ability, catalog=_catalog)
    alternate_price = zero_equip_price(host, seat, source, ability)
    if alternate_price is None:
        from ..cycling_alt_cost import (
            CYCLING_PAYMENT_OPTIONS,
            PRINTED_CYCLING_PAYMENT,
            ZERO_CYCLING_PAYMENT,
            zero_cycling_price,
        )

        alt_cycle = zero_cycling_price(host, seat, source, ability)
        if alt_cycle is None:
            return printed
        alt_res = _build_priced_activation_offer(
            host, seat, source, ability, priced_ability=alt_cycle, catalog=_catalog,
        )
        if alt_res.offer is None:
            return printed
        variants = []
        for result, name, label in (
            (printed, PRINTED_CYCLING_PAYMENT, "Pay the cycling cost"),
            (alt_res, ZERO_CYCLING_PAYMENT, "Pay {0} instead"),
        ):
            if result.offer is not None:
                payload = thaw_json(result.offer.payload)
                variants.append({"id": name, "label": label, **{
                    field: payload[field] for field in ("cost_summary", "cost_options", "choice_schema", "target_schema", "target_costs")
                    if field in payload
                }})
        chosen = printed if printed.offer is not None else alt_res
        payload = thaw_json(chosen.offer.payload)
        payload.pop("cost_options", None)
        payload.pop("choice_schema", None)
        payload[CYCLING_PAYMENT_OPTIONS] = variants
        return replace(chosen, offer=replace(chosen.offer, payload=freeze_json(payload)))
    alternate = _build_priced_activation_offer(
        host, seat, source, ability, priced_ability=alternate_price, catalog=_catalog,
    )
    if alternate.offer is None:
        return printed

    variants = []
    for result, name, label in (
        (printed, PRINTED_EQUIP_PAYMENT, "Pay the Equip cost"),
        (alternate, ZERO_EQUIP_PAYMENT, "Use the first Equip alternative"),
    ):
        if result.offer is not None:
            payload = thaw_json(result.offer.payload)
            variants.append({"id": name, "label": label, **{
                field: payload[field] for field in ("cost_summary", "cost_options", "choice_schema", "target_schema", "target_costs")
                if field in payload
            }})
    chosen = printed if printed.offer is not None else alternate
    payload = thaw_json(chosen.offer.payload)
    payload.pop("cost_options", None)
    payload.pop("choice_schema", None)
    payload[EQUIP_PAYMENT_OPTIONS] = variants
    return replace(chosen, offer=replace(chosen.offer, payload=freeze_json(payload)))


__all__ = [
    "ActivationProposalHost",
    "build_activation_offer",
    "build_activation_proposal",
]


def _activation_alternative_price(host, request, source, ability, response):
    equip_payment = response.get(EQUIP_PAYMENT_FIELD)
    priced_ability = selected_equip_price(host, request.actor, source, ability, equip_payment)
    from ..cycling_alt_cost import (
        CYCLING_PAYMENT_FIELD,
        ZERO_CYCLING_PAYMENT,
        selected_cycling_price,
    )

    cycling_payment = response.get(CYCLING_PAYMENT_FIELD)
    if priced_ability is ability:
        priced_ability = selected_cycling_price(host, request.actor, source, ability, cycling_payment)
    if priced_ability is not ability and any(field in response for field in ("cost_cards", "cost_option")):
        raise ActivationProposalError("This Equip alternative does not pay the printed Equip cost", reason="equip_payment_fields")
    details = {}
    if equip_payment == ZERO_EQUIP_PAYMENT:
        details[EQUIP_PAYMENT_FIELD] = equip_payment
    if cycling_payment == ZERO_CYCLING_PAYMENT:
        details[CYCLING_PAYMENT_FIELD] = cycling_payment
    return priced_ability, details
