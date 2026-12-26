from __future__ import annotations

"""Offer and commit represented face-down turn-up special actions."""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from ..cost_payments import ManaCostPayment

from ..compiled_morph import compiled_fixed_mana_face_down_method_spec
from ..counter_placement import (
    commit_prepared_counter_placements,
    CounterPlacementError,
    CounterPlacementRequest,
    prepare_counter_placements,
)
from ..errors import GameRuleError
from ..face_up_effect_model import TURN_FACE_UP_ACTOR_CAPABILITY, TURN_FACE_UP_ACTOR_FIELD, TURN_FACE_UP_EVENT
from ..life_state import LifeStateError, pay_life_cost
from ..mana_undo import clear_mana_undo_stack
from ..morph import (
    current_face_up_has_face_down_method,
    FACE_DOWN_CAST_METHODS,
    MEGAMORPH_CAST_METHOD,
    MORPH_TURN_UP_X_ANNOTATION,
    morph_turn_up_x_annotation,
    parse_morph_turn_up_x,
    public_face_down_method,
    MorphError,
    TURN_UP_ANNOUNCED_X_FIELD,
    validate_morph_face_down_state,
    VariableXFaceDownMethodSpec,
)
from ..printed_mana_cost_model import PRINTED_PHYREXIAN_LIFE_FIELD, cast_snow_payment_kwargs, printed_phyrexian_life_payment
from ..zone_object_state import ZoneObjectStateError
from ..zone_transitions import ZoneTransitionOwner
from .action_proposals import ActionOffer, freeze_json
from .event_subscriptions import event_has_capability_subscriber


def dispatch_permanent_turn_face_up(host, card, actor, *, announced_x: int | None = None):
    types = sorted(host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0])
    facts = {"card": card.ref, "object_ref": card.ref, "object_id": card.object_id,
             "logical_object_id": card.logical_object_id, "controller": card.controller,
             "types": types}
    if announced_x is not None:
        if type(announced_x) is not int or announced_x < 0:
            raise GameRuleError("Announced X must be a nonnegative integer")
        facts[TURN_UP_ANNOUNCED_X_FIELD] = announced_x
    if event_has_capability_subscriber(host, TURN_FACE_UP_EVENT, TURN_FACE_UP_ACTOR_CAPABILITY):
        facts[TURN_FACE_UP_ACTOR_FIELD] = actor
    host._dispatch_semantic_event(
        TURN_FACE_UP_EVENT, facts, sources=host._semantic_event_sources(zones={"battlefield", "graveyard"}),
    )


class MorphActionHost(Protocol):
    state: Any
    seats: Sequence[str]
    turn_priority: Any

    def _check_priority(self, seat: str) -> None: ...

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str],
        controlled_only: bool = False,
    ) -> Any: ...

    def _cost_is_affordable(
        self,
        seat: str,
        requirements: Mapping[str, int],
        *,
        spend_context: Any = None,
        snow_required: int = 0,
    ) -> bool: ...

    def _pay_for_cost(
        self,
        seat: str,
        requirements: Mapping[str, int],
        response: Mapping[str, Any],
        *,
        spend_context: Any = None,
        snow_required: int = 0,
    ) -> ManaCostPayment: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        **kwargs: Any,
    ) -> list[str]: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> Sequence[Any]: ...

def _eligible_spec(host: MorphActionHost, seat: str, card: Any, *, method: str | None = None, face_up_ability=None) -> Any | None:
    if getattr(card,'permanent_composition',None) is not None:
        from .composition_face_up import selected_composed_turn_up_option
        option=selected_composed_turn_up_option(host,seat,card,method=method,source_key=face_up_ability)
        return option.spec if option is not None else None
    if face_up_ability is not None:return None
    from ..manifest import cloak_turn_up_spec, manifest_turn_up_spec

    cards = getattr(getattr(host, "state", None), "cards", None)
    if isinstance(cards, Mapping) and cards.get(card.object_id) is not card:
        return None
    cause = public_face_down_method(card)
    if cause is None:
        return None
    manifested = cause == "manifest"
    cloaked = cause == "cloak"
    effect_face_down = cause == "effect"
    if manifested and method in {None, 'manifest'}:
        return manifest_turn_up_spec(host, seat, card)
    if cloaked and method in {None, 'cloak'}:
        return cloak_turn_up_spec(host, seat, card)
    if (
        card.zone != "battlefield"
        or card.controller != seat
        or card.phased_out
        or card.object_kind != "card" and not (effect_face_down and card.is_token)
        or not card.face_down
        or not (effect_face_down or cloaked) and card.annotations.get("copy_overrides") is not None
    ):
        return None
    if not (manifested or cloaked or effect_face_down):
        declared = cause
        if method is not None and method != declared:
            return None
        method = declared
    if method not in FACE_DOWN_CAST_METHODS:
        return None
    spec = compiled_fixed_mana_face_down_method_spec(
        host,
        card,
        method=method,
        use_copiable_source=effect_face_down or cloaked,
    )
    if spec is None:
        return None
    try:
        if not (manifested or cloaked or effect_face_down):
            validate_morph_face_down_state(card, spec)
        if not current_face_up_has_face_down_method(
            host,
            card,
            method=spec.method,
        ):
            return None
    except (MorphError, ValueError):
        return None
    return spec


def build_turn_face_up_offer(
    host: MorphActionHost,
    seat: str,
    card: Any,
    *,
    method: str | None = None,
    mana_cost_option: str | None = None,
    announced_x: int | None = None,
    face_up_ability=None,
) -> ActionOffer | None:
    offer, _ = _offer_and_spec(
        host,
        seat,
        card,
        method=method,
        mana_cost_option=mana_cost_option,
        announced_x=announced_x,
        face_up_ability=face_up_ability,
    )
    return offer


def _offer_and_spec(host, seat, card, *, method, mana_cost_option, announced_x=None, face_up_ability):
    if getattr(card, "permanent_composition", None) is not None:
        if announced_x is not None:
            return None, None
        return _composed_offer_and_spec(host, seat, card, method=method,
            mana_cost_option=mana_cost_option, face_up_ability=face_up_ability)
    spec = _eligible_spec(host, seat, card, method=method, face_up_ability=face_up_ability)
    if spec is None:
        return None, None
    return _build_turn_face_up_offer(host, seat, card, spec,
        method=method, mana_cost_option=mana_cost_option, announced_x=announced_x), spec


def _composed_offer_and_spec(host,seat,card,*,method,mana_cost_option,face_up_ability):
    from .composition_face_up import composed_turn_up_options
    options=composed_turn_up_options(host,seat,card)
    selected=next((option for option in options if (method is None or option.spec.method==method)
        and (face_up_ability is None or option.source_key==face_up_ability)),None)
    if selected is None:return None,None
    return _build_turn_face_up_offer(host,seat,card,selected.spec,method=selected.spec.method,
        mana_cost_option=mana_cost_option,face_up_ability=selected.source_key,
        extra_source=selected!=options[0]),selected.spec


def _turn_face_up_context(host, card):
    effective = getattr(host, "_effective_type_parts", None)
    if callable(effective) and "creature" in effective(card)[0]:
        return "mana-turn-creature-face-up-v1"
    return "mana-turn-face-up-v1"


def _build_turn_face_up_offer(host, seat, card, spec, *, method, mana_cost_option, announced_x=None, face_up_ability=None, extra_source=False):
    from ..semantic_runtime.face_up_admission import attached_face_up_is_prohibited

    if attached_face_up_is_prohibited(host, card):
        return None
    from .nonmana_morph_costs import nonmana_morph_offer_fields

    nonmana_fields = nonmana_morph_offer_fields(host, seat, spec)
    if nonmana_fields is None:
        return None

    is_variable_x = isinstance(spec, VariableXFaceDownMethodSpec)
    if is_variable_x:
        if mana_cost_option is not None or type(announced_x) is not int or announced_x < 0:
            return None
        requirements = spec.resolve_requirements(announced_x)
        price = spec.resolved_cost_text(announced_x)
        options = ()
        symbol_costs = {}
    else:
        if announced_x is not None:
            return None
        options = getattr(spec, 'mana_cost_options', ())
        requirements = spec.requirements_dict
        symbol_costs = {}
        if options:
            option = next((value for value in options
                if type(mana_cost_option) is str and value.option_id == mana_cost_option), None)
            if option is None:
                return None
            requirements = dict(option.requirements)
            if option.life_payment:
                if host.state.players[seat].life < option.life_payment:
                    return None
                symbol_costs[PRINTED_PHYREXIAN_LIFE_FIELD] = option.life_payment
            if option.snow_payment:
                symbol_costs['snow'] = option.snow_payment
        elif mana_cost_option is not None:
            return None
        price = spec.cost_text
        if options:
            price = ''.join(f'{{{requirements[key]}}}' if key == 'GENERIC' else f'{{{key}}}' * requirements[key]
                            for key in ('GENERIC', 'W', 'U', 'B', 'R', 'G', 'C') if requirements[key])
            price += '{S}' * symbol_costs.get('snow', 0)
            if life := printed_phyrexian_life_payment(symbol_costs):
                price += f' and {life} life' if price else f'{life} life'
    if not host._cost_is_affordable(
        seat,
        requirements,
        spend_context=_turn_face_up_context(host, card),
        **cast_snow_payment_kwargs(symbol_costs),
    ):
        return None
    label = (
        f"Turn {card.printed_name} face up — {price} (X={announced_x})"
        if is_variable_x
        else f"Turn {card.printed_name} face up — {price}"
    )
    return ActionOffer(
        action_id=f"turn-face-up:{card.ref}" + (f':{method}' if method is not None
            and public_face_down_method(card) in ("manifest", "cloak", "effect") else '')
            + (f':{mana_cost_option}' if mana_cost_option is not None else '')
            + (f':x={announced_x}' if is_variable_x else '')
            + (f':ability:{face_up_ability}' if extra_source else ''),
        action="turn_face_up",
        seat=seat,
        label=label,
        expiry_revision=host.state.revision,
        payload=freeze_json(
            {
                "kind": "turn_face_up",
                "card": card.ref,
                "cost": spec.cost_text,
                "requirements": requirements,
                "auto_pay": True,
                "method": spec.method,
                **({"x": announced_x, "x_symbols": spec.x_symbols} if is_variable_x else {}),
                **({'face_up_ability':face_up_ability} if face_up_ability is not None else {}),
                **({'mana_cost_option': mana_cost_option} if options else {}),
                **symbol_costs,
                **nonmana_fields,
            }
        ),
    )


def build_turn_face_up_offers(host, seat, card, *, max_x: int | None = None):
    if max_x is not None and (type(max_x) is not int or max_x < 0):
        return ()
    if getattr(card,'permanent_composition',None) is not None:
        from .composition_face_up import composed_turn_up_options
        offers=[]
        for index,choice in enumerate(composed_turn_up_options(host,seat,card)):
            for option in getattr(choice.spec,'mana_cost_options',()) or (None,):
                offer=_build_turn_face_up_offer(host,seat,card,choice.spec,method=choice.spec.method,
                    mana_cost_option=option.option_id if option is not None else None,
                    face_up_ability=choice.source_key,extra_source=index>0)
                if offer is not None:offers.append(offer)
        return tuple(offers)
    cause = public_face_down_method(card)
    if cause is None:
        return ()
    methods = (cause, *FACE_DOWN_CAST_METHODS) if cause in ("manifest", "cloak") else (
        FACE_DOWN_CAST_METHODS if cause == "effect" else (None,))
    offers = []
    for method in methods:
        spec = _eligible_spec(host, seat, card, method=method)
        if spec is None:
            continue
        if isinstance(spec, VariableXFaceDownMethodSpec):
            if max_x is None:
                continue
            for x_choice in range(max_x + 1):
                offer = _build_turn_face_up_offer(host, seat, card, spec, method=method,
                    mana_cost_option=None, announced_x=x_choice)
                if offer is not None:
                    offers.append(offer)
            continue
        options = getattr(spec, 'mana_cost_options', ())
        for option in options or (None,):
            offer = _build_turn_face_up_offer(host, seat, card, spec, method=method,
                mana_cost_option=option.option_id if option is not None else None)
            if offer is not None:
                offers.append(offer)
    return tuple(offers)


def _resolve_turn_face_up_offer_and_spec(
    host: MorphActionHost,
    seat: str,
    card: Any,
    response: Mapping[str, Any],
    method: str | None,
    *,
    reject_fixed_special_action_x: Any,
) -> tuple[ActionOffer | None, Any, int | None]:
    announced_x: int | None = None
    if getattr(card, "permanent_composition", None) is not None:
        reject_fixed_special_action_x(response)
        offer, spec = _composed_offer_and_spec(
            host, seat, card, method=method,
            mana_cost_option=response.get('mana_cost_option'),
            face_up_ability=response.get('face_up_ability'),
        )
        return offer, spec, announced_x
    spec = _eligible_spec(host, seat, card, method=method, face_up_ability=response.get('face_up_ability'))
    if isinstance(spec, VariableXFaceDownMethodSpec):
        try:
            announced_x = parse_morph_turn_up_x(response)
        except MorphError as exc:
            raise GameRuleError(str(exc)) from exc
        offer = _build_turn_face_up_offer(
            host, seat, card, spec, method=method,
            mana_cost_option=response.get('mana_cost_option'),
            announced_x=announced_x,
        )
    else:
        reject_fixed_special_action_x(response)
        offer = (
            _build_turn_face_up_offer(
                host, seat, card, spec, method=method,
                mana_cost_option=response.get('mana_cost_option'),
            )
            if spec is not None
            else None
        )
    return offer, spec, announced_x


def _log_public_turn_face_up_cost(
    host: MorphActionHost,
    seat: str,
    card: Any,
    spec: Any,
    announced_x: int | None,
) -> None:
    from ..face_down_characteristics_model import face_down_characteristics_mode
    from ..morph import DISGUISE_CAST_METHOD

    # Public cost only. The priority transaction discards tentative log entries
    # on payment failure or interruption. Preserve legacy checkpoint logs.
    if spec.method in ("manifest", "cloak") and face_down_characteristics_mode(host) == 1:
        shown = spec.printed_cost or spec.cost_text
        host._log(
            seat, f"permanent.show_{spec.method}_cost",
            f"{seat} showed that {card.ref} is a creature card with mana cost {shown}.",
            {"object": card.ref, "cost": shown, "card_type": "Creature"},
        )
    elif spec.method == DISGUISE_CAST_METHOD and face_down_characteristics_mode(host) == 1:
        host._log(
            seat, "permanent.show_disguise_cost",
            f"{seat} showed a disguise cost of {spec.cost_text} for {card.ref}.",
            {
                "object": card.ref,
                "cost": spec.cost_text,
                **({TURN_UP_ANNOUNCED_X_FIELD: announced_x} if announced_x is not None else {}),
            },
        )


def _apply_megamorph_counters_or_validate_journal(
    host: MorphActionHost,
    seat: str,
    card: Any,
    spec: Any,
    offer: ActionOffer,
    response: Mapping[str, Any],
    copy_selections: Any,
    *,
    morph_zone_cost: Any,
) -> None:
    if spec.method == MEGAMORPH_CAST_METHOD:
        payment_id = str(
            response.get("_mana_payment_id") or offer.fingerprint
        )
        event_id = (
            f"counter.place:{payment_id}:{card.ref}:megamorph"
        )
        raw_journal = response.get("_mana_replacement_selections") or {}
        if (
            not isinstance(raw_journal, Mapping)
            or set(raw_journal) - {event_id}
        ):
            raise GameRuleError(
                "The Megamorph replacement journal is malformed"
            )
        selections = raw_journal.get(event_id) or ()
        if not isinstance(selections, (list, tuple)):
            raise GameRuleError(
                "The Megamorph replacement selections are malformed"
            )
        try:
            prepared = prepare_counter_placements(
                host,
                (
                    CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=card.object_id,
                        counter_name="+1/+1",
                        amount=1,
                        placing_player=seat,
                        source_ref=card.ref,
                    ),
                ),
                selections=tuple(selections),
                event_ids=(event_id,),
            )
            commit_prepared_counter_placements(
                host,
                prepared,
                reason="Megamorph turn-face-up effect",
            )
        except CounterPlacementError as exc:
            raise GameRuleError(str(exc)) from exc
    elif response.get("_mana_replacement_selections") and morph_zone_cost(spec) is None:
        from ..mana_mode_effects import mana_result_event_belongs_to_payment

        journal = response["_mana_replacement_selections"]
        if not copy_selections or not all(mana_result_event_belongs_to_payment(event_id, response["_mana_payment_id"])
                for event_id in journal):
            raise GameRuleError("Turn-face-up replacement selections require Megamorph")


def commit_turn_face_up(
    host: MorphActionHost,
    *,
    seat: str,
    response: Mapping[str, Any],
) -> None:
    host._check_priority(seat)
    from .game_numbers import reject_fixed_special_action_x
    ref = response.get("card") or response.get("id")
    if type(ref) is not str or not ref:
        reject_fixed_special_action_x(response)
        raise GameRuleError("Turn-face-up actions require a card ref")
    # CR 107.3d / 702.37f: variable-{X} turn-face-up costs require resolving the
    # face-down permanent's spec, so reject injected X before _resolve_object
    # whenever the seat controls no face-down battlefield permanent at all.
    if "x" in response or "x_value" in response:
        cards = getattr(getattr(host, "state", None), "cards", None)
        if isinstance(cards, Mapping) and not any(
            getattr(candidate, "zone", None) == "battlefield"
            and getattr(candidate, "controller", None) == seat
            and bool(getattr(candidate, "face_down", False))
            and not bool(getattr(candidate, "phased_out", False))
            for candidate in cards.values()
        ):
            reject_fixed_special_action_x(response)
    card = host._resolve_object(
        seat,
        ref,
        zones={"battlefield"},
        controlled_only=True,
    )
    method = response.get('method')
    if method is not None and type(method) is not str:
        reject_fixed_special_action_x(response)
        raise GameRuleError("Invalid turn-face-up method")
    offer, spec, announced_x = _resolve_turn_face_up_offer_and_spec(
        host, seat, card, response, method,
        reject_fixed_special_action_x=reject_fixed_special_action_x,
    )
    if offer is None:
        raise GameRuleError("This permanent cannot currently be turned face up")
    if not offer.matches_submission(response, revision=host.state.revision):
        raise GameRuleError("The advertised turn-face-up action is stale")
    from ..replacement.face_status_copy import split_face_up_copy_payment

    try:
        response,copy_selections=split_face_up_copy_payment(card,response)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    price = offer.to_dict()
    requirements = price['requirements']
    from ..composition_face_changes import current_face_up_subject
    subject = current_face_up_subject(host.state, card)
    incarnation = card.logical_object_id
    _log_public_turn_face_up_cost(host, seat, card, spec, announced_x)
    clear_mana_undo_stack(host.state.players[seat].stats)
    mana_payment = host._pay_for_cost(
        seat,
        requirements,
        response,
        spend_context=_turn_face_up_context(host, card),
        **cast_snow_payment_kwargs(price),
    )
    if current_face_up_subject(host.state, card) != subject:
        raise GameRuleError("The face-down permanent changed during mana payment")
    spent, activations = mana_payment.spent, mana_payment.activations
    life_paid = printed_phyrexian_life_payment(price)
    if life_paid:
        try:
            pay_life_cost(host, seat, life_paid)
        except LifeStateError as exc:
            raise GameRuleError(str(exc)) from exc
    from .nonmana_morph_costs import pay_nonmana_morph_cost, morph_zone_cost
    pay_nonmana_morph_cost(host, seat, card, spec, response)
    if card.zone != 'battlefield' or card.logical_object_id != incarnation:
        # Returning this very permanent can be the advertised cost. Other
        # changes invalidate the quote and unwind via the priority transaction.
        zone_cost = morph_zone_cost(spec)
        if (zone_cost is None or zone_cost.choice_field != "return_cards"
                or ref not in (response.get(zone_cost.choice_field) or ())):
            raise GameRuleError("The face-down permanent changed during payment")
        host.turn_priority.complete_special_action(seat)
        return
    if current_face_up_subject(host.state, card) != subject:
        raise GameRuleError("The face-down permanent changed during payment")
    try:
        changed=ZoneTransitionOwner(host).turn_face_up(card,viewers=tuple(host.seats),copy_selections=copy_selections)
    except ZoneObjectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    if not changed:
        host.turn_priority.complete_special_action(seat)
        return
    _apply_megamorph_counters_or_validate_journal(
        host, seat, card, spec, offer, response, copy_selections,
        morph_zone_cost=morph_zone_cost,
    )
    if announced_x is not None:
        card.annotations[MORPH_TURN_UP_X_ANNOTATION] = morph_turn_up_x_annotation(
            card,
            method=spec.method,
            announced_x=announced_x,
        )
    host._log(
        seat,
        "permanent.turn_face_up",
        f"{seat} turned {card.ref} {card.printed_name} face up.",
        {
            "object": card.ref,
            "method": spec.method,
            "requirements": requirements,
            **({TURN_UP_ANNOUNCED_X_FIELD: announced_x} if announced_x is not None else {}),
            "payment": {key: value for key, value in spent.items() if value},
            **({'life_paid': life_paid} if life_paid else {}),
            "mana_sources": [
                activation.get("source_ref") or activation.get("source")
                for activation in activations
            ],
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[seat],
    )
    dispatch_permanent_turn_face_up(host, card, seat, announced_x=announced_x)
    host.turn_priority.complete_special_action(seat)


__all__ = [
    "build_turn_face_up_offer",
    "commit_turn_face_up",
    "MorphActionHost",
]
