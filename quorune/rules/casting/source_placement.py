"""Casting source authority, prospective prices, and immediate triggers."""
from collections import ChainMap
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from ...cast_source_placement_model import cast_source_placement_version
from ...cost_payments import _cost_is_affordable as _stock_payment_check, cost_affordability_quote as _stock_cost_quote
from .public_conditions import prospective_cost_condition_view
from ...characteristic_read_frames import CharacteristicReadHost as _ProspectiveCharacteristicReadHost
from ...characteristic_read_frames import CharacteristicStateView, memoized_characteristic_read
from ..cast_cascade_grants import (
    CastCascadeScope, announced_cascade_context, commit_cast_cascade_grants, reserve_cast_cascade_grants,
)
from ..next_cast_counter_protection import (
    NextCastProtectionScope, announced_protection_context, commit_next_cast_protection, reserve_next_cast_protection,
)


def revalidate_cast_source(host, proposal, details, response):
    """Resolve the exact declared source and recheck any live library access."""
    from .model import CastProposalError

    if proposal.origin == "outside":
        from ..named_card_copy import require_outside_cast_copy

        card = require_outside_cast_copy(host, proposal.seat, proposal.card_ref)
    else:
        card = host._resolve_object(proposal.seat, proposal.card_ref, zones={proposal.origin}, owned_only=False)
    if getattr(card, "object_kind", None) == "dungeon":
        raise CastProposalError("A dungeon cannot be cast", reason="invalid_source")
    if card.object_id != proposal.object_id or card.zone != proposal.origin:
        raise CastProposalError('The casting source changed after proposal construction', reason='stale_source')
    from ..action_proposals import CastProposal
    if isinstance(proposal, CastProposal):
        from ..fixed_payment_groups import FIXED_DISCARD_SACRIFICE_ORDER
        from ...util import stable_json
        from ...object_query import require_attempting_player, ObjectQueryError

        try:
            actor = require_attempting_player(proposal.seat, host.state)
        except ObjectQueryError as exc:
            raise CastProposalError("Invalid attempting player", reason="invalid_actor") from exc
        selected = details.get("selected_cost_option")
        if details.get("adventure_recast") is True:
            from ...adventure import adventure_cast_permission
            from .face_queries import selected_cast_card_view
            if details.get("cast_authority", {}).get("incarnation") != card.logical_object_id:
                raise CastProposalError("The Adventure changed incarnation", reason="stale_source")
            view = selected_cast_card_view(host, card, proposal.face, details.get("cast_method"))
            if not adventure_cast_permission(host, actor, view):
                raise CastProposalError("The Adventure lost its exile permission", reason="stale_source")
        if not isinstance(selected, dict) or stable_json(details.get("cast_authority")) != stable_json({
            "actor": actor,
            "incarnation": card.logical_object_id,
            "payment_order": selected.get(FIXED_DISCARD_SACRIFICE_ORDER),
        }):
            raise CastProposalError("Changed casting authority or payment order", reason="stale_source")
    if card.zone == "exile":
        from .disturb_costs import current_exile_view_allowed, cast_view_zone_permission
        from .face_queries import selected_cast_card_view

        if (not current_exile_view_allowed(host, proposal.seat, card)
                or host.state.cards.get(card.object_id) is not card):
            raise CastProposalError("Exile view permission expired", reason="stale_source")
        if card.face_down and details.get("during_resolution") is not True:
            view = selected_cast_card_view(host, card, proposal.face, details.get("cast_method"))
            if not cast_view_zone_permission(host, proposal.seat, view):
                raise CastProposalError("Exile cast permission expired", reason="stale_source")
    record = host.card_record(card)
    if record is None:
        raise CastProposalError('The casting card record is unavailable')
    from ..p2_b46 import LIBRARY_POWER_HASTE

    if (LIBRARY_POWER_HASTE in details.get("selected_cost_option", {})
            and (card.zone != "library" or details.get("resolving_library_authority") is True)):
        raise CastProposalError("Library haste requires an ordinary top-card cast", reason="stale_library_top_permission")
    if details.get('resolving_library_authority') is True and (
            card.zone!='library' or details.get('during_resolution') is not True):
        raise CastProposalError('Resolving library authority changed its original source')
    if card.zone == 'library' and details.get('resolving_library_authority') is not True:
        from ...morph import FACE_DOWN_CAST_METHODS
        from .face_queries import selected_cast_card_view, validate_library_top_cast_commit

        method = details.get('cast_method')
        view = selected_cast_card_view(host, card, proposal.face, method)
        try:
            validate_library_top_cast_commit(host, proposal.seat, view, details['selected_cost_option'], response,
                face_down=method in FACE_DOWN_CAST_METHODS)
        except ValueError as exc:
            raise CastProposalError(str(exc), reason='stale_library_top_permission') from exc
    return card, record, host.semantics.get(proposal.semantic_key)


@dataclass(frozen=True, slots=True)
class _XPaymentQuote:
    """Share discovery, never a payment result, across one X search."""

    source: object
    caster: str
    context: object
    prepare: Callable


_CONVOKE_CAPACITY_MINIMUM = 6


@dataclass(slots=True)
class _CastManaInputs:
    """One prospective source snapshot for the solver and its upper bound."""

    view: _ProspectiveCharacteristicReadHost
    caster: str
    context: object
    sources: tuple | None = None

    def __getattr__(self, name):
        return getattr(self.view, name)

    def available_mana_sources(self, seat, *, spend_context=None):
        if seat != self.caster or spend_context is not self.context:
            return self.view.available_mana_sources(seat, spend_context=spend_context)
        if self.sources is None:
            self.sources = tuple(self.view.available_mana_sources(seat, spend_context=spend_context))
        return self.sources


@dataclass(frozen=True,slots=True)
class _CastAffordabilityHost:
    original: object
    source: object
    x_quote: _XPaymentQuote | None = field(default=None, compare=False, repr=False)

    def __getattr__(self,name):return getattr(self.original,name)

    def _mana_quote(self, seat, spend_context):
        from ...cost_payments import _cost_is_affordable, cost_affordability_quote

        bound = self.x_quote
        if (bound is not None and bound.source is self.source
                and bound.caster == seat and bound.context is spend_context):
            return bound.prepare()

        def prepare():
            read_host = memoized_characteristic_read(
                self.original, ("cast-payment-inputs", id(self.source), seat),
                lambda: prospective_characteristic_read_host(self.original, seat, self.source),
                identity=self.source, immutable=True,
            )
            if (type(self) is _CastAffordabilityHost and type(read_host) is _ProspectiveCharacteristicReadHost
                    and cost_affordability_quote is _stock_cost_quote and _cost_is_affordable is _stock_payment_check
                    and len(read_host.state.players[seat].zones.get("battlefield", ())) >= _CONVOKE_CAPACITY_MINIMUM):
                inputs = _CastManaInputs(read_host, seat, spend_context)
                quote = cost_affordability_quote(inputs, seat, spend_context=spend_context)
                quote.cast_inputs = inputs
                return quote
            return cost_affordability_quote(read_host, seat, spend_context=spend_context)

        # The quote retains a single exact prospective source and seat. A
        # different read frame prepares fresh inputs even for the same source.
        return memoized_characteristic_read(
            self.original, ("cast-mana-quote", id(self.source), seat, spend_context),
            prepare, identity=self.source,
        )

    def _cost_is_affordable(self, seat, requirements, *, spend_context=None, **kwargs):
        return self._mana_quote(seat, spend_context)(requirements, **kwargs)


_stock_cast_payment = _CastAffordabilityHost._cost_is_affordable


def prospective_characteristic_read_host(host,seat,source):
    view,_spell=prospective_cost_condition_view(host,seat,source)
    return _ProspectiveCharacteristicReadHost(view.original,view.state)


def prospective_cost_spell_row(host, caster, card, *, cast_type_line, face_down_method):
    """Read the declared spell's characteristics after proposed stack placement."""
    from ...morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
    from ...object_query import object_query_result

    # Rebind characteristic readers to the proposed state through the actual engine.
    if isinstance(host, _CastAffordabilityHost):
        host = host.original
    candidate = card
    if face_down_method is not None:
        candidate = replace(card, face_down=True, annotations={
            **card.annotations, MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(face_down_method),
        })
    read_host = prospective_characteristic_read_host(host, caster, candidate)
    spell = read_host.state.cards[card.object_id]
    effective = read_host._effective_card_data(spell)
    type_line = (
        cast_type_line if cast_type_line is not None and face_down_method is None
        else str(effective.get("type_line") or "")
    )
    return object_query_result(
        spell, effective, type_parts=read_host._type_parts(type_line),
        known_to_actor=True, attached_to_ref=None,
    )


def casting_affordability_host(host,source):
    if isinstance(host,_CastAffordabilityHost):host=host.original
    if (cast_source_placement_version(getattr(getattr(host,'state',None),'cast_source_placement_version',None))==1
            and source.zone!='stack'):
        return _CastAffordabilityHost(host,source)
    return host


def cast_payment_read_host(host, caster):
    """Read each payer in the prospective stack view of the actual caster."""
    if isinstance(host, _CastAffordabilityHost):
        return prospective_characteristic_read_host(host.original, caster, host.source)
    return host


def quote_cast_affordability(host, caster, spend_context):
    """Reuse discovery only for this quote's exact prospective casting view."""

    quote = None

    def prepared_quote():
        nonlocal quote
        if quote is None:
            quote = host._mana_quote(caster, spend_context)
        return quote

    def can_pay(requirements, life_budget=None, *, exclude_sources=None, snow_required=0):
        budget = {} if life_budget is None else {"life_budget": life_budget}
        if not isinstance(host, _CastAffordabilityHost):
            return host._cost_is_affordable(
                caster, requirements, spend_context=spend_context,
                exclude_sources=exclude_sources, snow_required=snow_required, **budget,
            )
        return prepared_quote()(requirements, exclude_sources=exclude_sources, snow_required=snow_required, **budget)

    def batch_for_plain_costs(demands):
        if not isinstance(host, _CastAffordabilityHost):
            return None
        return prepared_quote().batch_for_plain_costs(demands)

    can_pay.batch_for_plain_costs = batch_for_plain_costs
    if type(host) is _CastAffordabilityHost and _CastAffordabilityHost._cost_is_affordable is _stock_cast_payment:
        can_pay.payment_host = replace(host, x_quote=_XPaymentQuote(host.source, caster, spend_context, prepared_quote))
    return can_pay


def prospective_sacrifice_read_host(host, actor, source_object_id):
    """A declared sacrifice price reads the post-placement payment state."""
    if isinstance(host, _CastAffordabilityHost):host = host.original
    source = host.state.cards.get(source_object_id)
    if (source is not None and source.zone != 'stack'
            and cast_source_placement_version(getattr(host.state, 'cast_source_placement_version', None)) == 1):
        return prospective_characteristic_read_host(host, actor, source)
    return host


def prospective_fixed_tap_price_host(host, seat, source_object_id, tapped):
    """Read a later zone price after the reserved tap, without changing game state."""
    base = prospective_sacrifice_read_host(host, seat, source_object_id)
    original = base.original if isinstance(base, _ProspectiveCharacteristicReadHost) else base
    changes = {card.object_id: replace(base.state.cards[card.object_id], tapped=True) for card in tapped}
    state = CharacteristicStateView(base.state, ChainMap(MappingProxyType(changes), base.state.cards),
        base.state.players)
    return _ProspectiveCharacteristicReadHost(original, state)


def power_sacrifice_read_host(host, actor, source_object_id):
    return prospective_sacrifice_read_host(host, actor, source_object_id)


@dataclass(frozen=True, slots=True)
class AnnouncedCastGrants:
    """Keep both reservations with the proposed spell until its costs are accepted."""

    cascade: tuple[CastCascadeScope, ...]
    protection: tuple[NextCastProtectionScope, ...]

    @classmethod
    def reserve(cls, host, proposal):
        return cls(reserve_cast_cascade_grants(host, proposal), reserve_next_cast_protection(host, proposal))

    def context(self):
        return {**announced_cascade_context(self.cascade), **announced_protection_context(self.protection)}

    def commit(self, host, proposal):
        stats = host.state.players[proposal.seat].stats
        turn_sequence = host.state.turn_sequence
        commit_cast_cascade_grants(stats, turn_sequence, self.cascade)
        commit_next_cast_protection(stats, turn_sequence, self.protection)


def observe_cast_source_placement(host, item) -> None:
    from ..state_triggers import observe_public_state_triggers
    from ..target_announcements import announce_initial_target_triggers

    observe_public_state_triggers(host)
    announce_initial_target_triggers(host, item)


def commit_cast_permissions(host, item, card, proposal, selected_option):
    """Bind spell-specific grants and consume one-shot casting permissions."""
    from ...continuous_effect_state import commit_paid_mana_haste
    from ..p2_b46 import commit_library_power_haste
    from ..classic_flash import commit_classic_flash_permission
    from ...preparation import consume_prepared_cast

    commit_paid_mana_haste(host, item, card)
    commit_library_power_haste(host, item, card, selected_option)
    commit_classic_flash_permission(host, proposal, card)
    consume_prepared_cast(host, card)


def reserve_exile_play(host, proposal, card, selected_option):
    """Lock source-bound play authority before moving a spell to the stack."""
    from .type_cast_grant import reserve_type_use
    from ..share_the_spoils import capture_play

    shared = capture_play(host, proposal.seat, card)
    reserve_type_use(host, proposal, card, selected_option)
    return shared


def commit_graveyard_cast_grants(host, proposal, card, selected_option):
    from ..loyalty_graveyard_cast import commit_loyalty_graveyard_cast_use

    commit_loyalty_graveyard_cast_use(selected_option, card, proposal)
    from ..opponents_graveyards_exile_cast import commit_targeted_exile_rider
    commit_targeted_exile_rider(selected_option, card, proposal)
    if proposal.origin == "graveyard":
        from ...semantic_runtime.static_control_07_runtime import commit_eighth_doctor_spell_cast
        commit_eighth_doctor_spell_cast(host, proposal, card, selected_option)
        from ..equipped_combat_damage_effects import commit_damaged_player_gy_cast_use
        commit_damaged_player_gy_cast_use(host, proposal, card, selected_option)
