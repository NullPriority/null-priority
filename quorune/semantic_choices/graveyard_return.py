"""Actor-scoped, non-target card choice followed by the existing return owner."""
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import combinations
import re

from ..public_characteristic_aggregates import reduce_public_characteristic_values
from ..replacement.immutable import FrozenMap
from ..public_zone_moves import PublicZoneMoveObject, PublicBattlefieldController
from ..rules.different_name_graveyard_return import different_name_limits
from ..semantic_runtime.zone_move_intent import FrontFaceGraveyardCreatureReturnIntent
from ..rules.graveyard_return_choices import (
    OPERATION, CAPABILITY, RETURN_PAIR_FIELD, chosen_different_name_permanent_move,
    defending_nonland_chooser_is_current,
    chosen_tapped_land_move, paired_graveyard_return_move, validate_return_choice,
)
from ..semantic_runtime.intents import RecordChoiceIntent, ReturnGraveyardCardToOwnerHandIntent
from .model import (AutoContinue, ObjectChoice, SemanticChoicePreparation, SemanticChoiceRequest,
    ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError)


def _return_identity(row):
    if any(type(value) is not str or not value for value in (row.ref, row.object_id, row.logical_object_id)):
        raise SemanticChoiceError('The selected graveyard identity is incomplete')
    prefix = row.object_id+'@'
    suffix = row.logical_object_id.removeprefix(prefix)
    if not row.logical_object_id.startswith(prefix) or re.fullmatch(r'0|[1-9][0-9]*', suffix) is None:
        raise SemanticChoiceError('The selected graveyard incarnation is malformed')
    return FrozenMap({'ref':row.ref, 'object_id':row.object_id, 'zone_change_counter':int(suffix)})


def _eligible_return_rows(query, actor, selection):
    refs = query.choice_candidate_refs()
    rows = tuple(query.object(ref, zones=('graveyard',)) for ref in refs)
    if (len(refs) != len(set(refs)) or any(row is None or row.owner != actor
            or row.token or not row.logical_object_id or not selection.matches(row) for row in rows)):
        raise SemanticChoiceError('Graveyard return candidates do not match their owned public query')
    if (selection.different_name_permanents or selection.combined_mana_value_return) and any(
        not row.physical_card for row in rows
    ):
        raise SemanticChoiceError("The return choices must be current physical cards")
    if not selection.greatest_power or not rows:
        return rows
    powers = tuple(0 if row.effective_power is None else row.effective_power for row in rows)
    maximum = reduce_public_characteristic_values(powers, 'maximum')
    return tuple(row for row, power in zip(rows, powers) if power == maximum)


def _return_intent(row, *, actor, reason):
    return ReturnGraveyardCardToOwnerHandIntent(actor=actor, object_ref=row.ref, reason=reason,
                                               target_snapshot=_return_identity(row))


def _assign_defending_return_chooser(effect, context):
    owner, defender = effect["graveyard_owner"], effect["defender"]
    active = context.query.active_seats
    opponents = tuple(seat for seat in active if seat != owner)
    eligible = (defender,) if defender in active else opponents or (owner,)
    branches = {seat: [{**dict(effect), "player": seat, "defender_chosen": True}] for seat in eligible}
    if len(eligible) == 1:
        next_effect, = branches[eligible[0]]
    else:
        next_effect = {"op": "choose_option", "player": owner,
                       "prompt": "Choose which opponent will select the graveyard card.",
                       "options": [{"id": seat, "label": seat} for seat in eligible],
                       "then_by_choice": branches}
    return SemanticChoicePreparation(None, FrozenMap(effect),
        auto_continue=AutoContinue(reason="Assign the required graveyard chooser", prepend_effects=(FrozenMap(next_effect),)))


@dataclass(frozen=True, slots=True)
class GraveyardReturnChoiceHandler:
    operation: str = OPERATION
    handler_id: str = 'choice.graveyard.own-return.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('109.5', '115.10a', '400.3', '400.7', '608.2c', '608.2d')
    capability_dependencies: tuple[str, ...] = (CAPABILITY, 'card.return.own_graveyard_to_owner_hand')
    continuation_fields: tuple[str, ...] = ('player', 'selection', '_choice_actor', '_legal_refs',
        '_legal_logical_ids', '_stack_label', "graveyard_owner", "defender", "defender_chosen")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ('prompt', 'objects', 'legal_actions.choice_schema.legal_refs')
    mutation_path: tuple[str, ...] = ('ReturnGraveyardCardToOwnerHandIntent', 'return_to_hand')
    replay_fixture: str = 'optional-own-graveyard-return'
    test_modules: tuple[str, ...] = ('tests.test_graveyard_return_choices',)

    def prepare(self, effect, context):
        try:
            selection = validate_return_choice(effect, actor=context.actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        owner = effect["graveyard_owner"] if selection.defending_nonland else context.actor
        if selection.defending_nonland:
            if owner != context.stack_controller or owner not in context.query.active_seats:
                raise SemanticChoiceError("Defending return lost the resolving controller's graveyard")
            if effect["defender_chosen"] and not defending_nonland_chooser_is_current(
                context.actor, owner, effect["defender"], context.query.active_seats,
            ):
                raise SemanticChoiceError("The assigned defending chooser is unavailable")
        elif (selection.required or selection.returns_to_battlefield) and context.actor != context.stack_controller:
            raise SemanticChoiceError('Graveyard return requires the resolving controller')
        if selection.returns_after_group_sacrifice and not selection.excluded_object_ids:
            raise SemanticChoiceError("The permanent return requires a committed creature exclusion")
        rows = _eligible_return_rows(context.query, owner, selection)
        if not rows:
            return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason='No eligible card in your graveyard'))
        if selection.defending_nonland and not effect["defender_chosen"]:
            return _assign_defending_return_chooser(effect, context)
        if selection.greatest_power and len(rows) == 1:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                preparation_intents=(_return_intent(rows[0], actor=context.actor, reason=context.stack_label),),
                auto_continue=AutoContinue(reason='Return the sole greatest-power creature card'),
            )
        for row in rows:
            _return_identity(row)
        refs = tuple(row.ref for row in rows)
        if selection.committed_creature_return:
            return _prepare_committed_return(effect, context, rows, selection.committed_count)
        if selection.combined_mana_value_return:
            return _prepare_combined_return(effect, context, rows, selection.total_mana_value_max)
        optional = not selection.required
        if selection.different_name_permanents:
            return _prepare_different_name_return(effect, context, rows)
        if selection.returns_tapped_land:
            prompt = 'You may return a land card from your graveyard to the battlefield tapped.'
        elif selection.defending_nonland:
            prompt = "Choose a nonland card in the attacker's graveyard to return."
        elif selection.returns_after_group_sacrifice:
            prompt = 'You may return another permanent card from your graveyard to the battlefield.'
        elif selection.returns_to_battlefield:
            prompt = 'You may return a creature card from your graveyard to the battlefield.'
        elif selection.greatest_power:
            prompt = 'Choose a tied greatest-power creature card to return to your hand.'
        elif selection.mandatory_hand_return:
            prompt = 'Choose a creature or planeswalker card to return to your hand.'
        else:
            prompt = 'You may return a card from your graveyard to your hand.'
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(prompt=prompt,
                choice=ObjectChoice(field_name='card', legal_refs=refs, zones=('graveyard',),
                    minimum=0 if optional else 1, maximum=1, optional=optional,
                    owner_relation="any" if selection.defending_nonland else "actor"),
                public_context=FrozenMap({'stack': context.stack_ref, 'operation': self.operation,
                    'objects': [{'id': row.ref, 'name': row.printed_name} for row in rows]})),
            continuation_effect=FrozenMap({**dict(effect), '_choice_actor': context.actor,
                '_legal_refs': refs, '_legal_logical_ids': {row.ref: row.logical_object_id for row in rows},
                '_stack_label': context.stack_label}))

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get('_choice_actor')
        try:
            selection = validate_return_choice(effect, actor=actor, continuation=True)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        refs, identities = effect['_legal_refs'], effect['_legal_logical_ids']
        label = effect['_stack_label']
        if (type(actor) is not str or not actor or not isinstance(refs, (tuple, list))
                or any(type(ref) is not str or not ref for ref in refs) or len(refs) != len(set(refs))
                or not isinstance(identities, Mapping) or set(identities) != set(refs)
                or any(type(value) is not str or not value for value in identities.values())
                or type(label) is not str or not label):
            raise SemanticChoiceError('Graveyard return continuation identities are malformed')
        if selection.different_name_permanents:
            return _complete_different_name_return(response, query, actor, selection, identities)
        if selection.combined_mana_value_return:
            return _complete_combined_return(selection, response, query, actor, refs, identities, label)
        selected = response.get('card')
        if selection.committed_creature_return:
            return _complete_committed_return(selection, response, query, actor, refs, identities, label)
        if selection.greatest_power:
            current = _eligible_return_rows(query, actor, selection)
            if (len(current) < 2 or tuple(refs) != tuple(row.ref for row in current)
                    or dict(identities) != {row.ref: row.logical_object_id for row in current}):
                raise SemanticChoiceError('The greatest-power graveyard choices changed')
            if type(selected) is not str or selected not in refs:
                raise SemanticChoiceError('Choose one of the tied greatest-power creature cards')
        elif not selection.required and (selected is None or selected == ''):
            return SemanticChoiceCompletion()
        elif type(selected) is not str or selected not in refs or selected not in query.choice_candidate_refs():
            prompt = ('Choose one of the eligible graveyard cards' if selection.required
                      else 'Choose one of the eligible graveyard cards or decline')
            raise SemanticChoiceError(prompt)
        owner = effect["graveyard_owner"] if selection.defending_nonland else actor
        if selection.defending_nonland and not defending_nonland_chooser_is_current(
            actor, owner, effect["defender"], query.active_seats,
        ):
            raise SemanticChoiceError("The assigned defending chooser is unavailable")
        row = query.object(selected, zones=('graveyard',))
        if (row is None or row.owner != owner or row.token or row.logical_object_id != identities[selected]
                or not selection.matches(row)):
            raise SemanticChoiceError('The selected graveyard incarnation is no longer eligible')
        if selection.returns_to_battlefield:
            card = PublicZoneMoveObject.from_row(row)
            if selection.returns_after_group_sacrifice:
                effect = chosen_different_name_permanent_move((card,))
            else:
                effect = chosen_tapped_land_move(card) if selection.returns_tapped_land else paired_graveyard_return_move((card,))
            return SemanticChoiceCompletion(prepend_effects=(FrozenMap(effect),))
        if selection.defending_nonland:
            mana_value = row.mana_value
            if (type(mana_value) not in (int, float) or not mana_value >= 0
                    or not float(mana_value).is_integer()):
                raise SemanticChoiceError("The selected graveyard card's mana value is unavailable")
            growth = (FrozenMap({"op": "modify_stats_until_end_of_turn", "card": "$source.zone_object",
                                 "power": int(mana_value), "toughness": 0}),) if mana_value else ()
            return SemanticChoiceCompletion(intents=(_return_intent(row, actor=owner, reason=label),),
                                            prepend_effects=growth)
        return SemanticChoiceCompletion(intents=(_return_intent(row, actor=actor, reason=label),))


def _prepare_different_name_return(effect, context, rows):
    refs = tuple(row.ref for row in rows)
    bounds = different_name_limits(tuple((row.ref, row.public_rules_names) for row in rows))
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose any number of differently named permanent cards to return to the battlefield.",
            choice=ObjectChoice(
                field_name="cards", legal_refs=refs, zones=("graveyard",), minimum=0,
                maximum=len(refs), optional=True, owner_relation="actor",
                schema_extras=FrozenMap({"subset_maxima": bounds}) if bounds else FrozenMap(),
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": OPERATION,
                "objects": [{"id": row.ref, "name": " // ".join(row.public_rules_names) or row.printed_name} for row in rows],
            }),
        ),
        continuation_effect=FrozenMap({
            **dict(effect), "_choice_actor": context.actor, "_legal_refs": refs,
            "_legal_logical_ids": {row.ref: row.logical_object_id for row in rows}, "_stack_label": context.stack_label,
        }),
    )


def _complete_different_name_return(response, query, actor, selection, identities):
    selected = response.get("cards", ())
    if (not isinstance(selected, (tuple, list)) or any(type(ref) is not str or not ref for ref in selected)
            or len(selected) != len(set(selected))):
        raise SemanticChoiceError("Choose an array of unique graveyard card references")
    if not selected:
        return SemanticChoiceCompletion()
    eligible = set(query.choice_candidate_refs())
    rows = []
    for ref in selected:
        row = query.object(ref, zones=("graveyard",))
        if (ref not in eligible or row is None or row.owner != actor or not row.physical_card
                or row.logical_object_id != identities.get(ref) or not selection.matches(row)):
            raise SemanticChoiceError("A chosen permanent card no longer matches its graveyard incarnation")
        rows.append(row)
    if different_name_limits(tuple((row.ref, row.public_rules_names) for row in rows)):
        raise SemanticChoiceError("Choose permanent cards with different names")
    effect = chosen_different_name_permanent_move(tuple(PublicZoneMoveObject.from_row(row) for row in rows))
    return SemanticChoiceCompletion(prepend_effects=(FrozenMap(effect),))


def _prepare_combined_return(effect, context, rows, maximum):
    rows = tuple(sorted(rows, key=lambda row: row.ref))
    refs = tuple(row.ref for row in rows)
    conflicts = tuple(
        {"refs": [first.ref, second.ref], "maximum": 1}
        for first, second in combinations(rows, 2)
        if first.mana_value + second.mana_value > maximum
    )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=f"Choose up to two creature cards with total mana value {maximum} or less.",
            choice=ObjectChoice(
                field_name="cards", legal_refs=refs, zones=("graveyard",), minimum=0,
                maximum=min(2, len(refs)), optional=True, owner_relation="actor",
                schema_extras=FrozenMap({"subset_maxima": conflicts}) if conflicts else FrozenMap(),
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": OPERATION,
                "objects": [{"id": row.ref, "name": row.printed_name} for row in rows],
            }),
        ),
        continuation_effect=FrozenMap({
            **effect, "_choice_actor": context.actor, "_legal_refs": refs,
            "_legal_logical_ids": {row.ref: row.logical_object_id for row in rows},
            "_stack_label": context.stack_label,
        }),
    )


def _complete_combined_return(selection, response, query, actor, refs, identities, label):
    selected = response.get("cards", ())
    if (not isinstance(selected, (list, tuple)) or len(selected) > 2
            or any(type(ref) is not str or ref not in identities for ref in selected)
            or len(set(selected)) != len(selected)):
        raise SemanticChoiceError("Choose up to two distinct creature cards from your graveyard")
    if not selected:
        return SemanticChoiceCompletion()
    current = {row.ref: row for row in _eligible_return_rows(query, actor, selection)}
    if any(ref not in current or current[ref].logical_object_id != identities[ref] for ref in selected):
        raise SemanticChoiceError("A chosen creature card no longer matches its graveyard incarnation")
    if sum(current[ref].mana_value for ref in selected) > selection.total_mana_value_max:
        raise SemanticChoiceError("The chosen creature cards exceed the total mana-value maximum")
    return _complete_creature_return_batch(actor, refs, selected, label)


def _prepare_committed_return(effect, context, rows, committed_count):
    count = min(committed_count, len(rows))
    refs = tuple(row.ref for row in rows)
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=f"Choose {count} creature card{'s' if count != 1 else ''} to return to the battlefield.",
            choice=ObjectChoice(
                field_name='cards', legal_refs=refs, zones=('graveyard',),
                minimum=count, maximum=count, owner_relation='actor',
                schema_extras=FrozenMap({'minimum': count, 'maximum': count}),
            ),
            public_context=FrozenMap({'stack': context.stack_ref, 'operation': OPERATION,
                'objects': [{'id': row.ref, 'name': row.printed_name} for row in rows]}),
        ),
        continuation_effect=FrozenMap({**effect, '_choice_actor': context.actor, '_legal_refs': refs,
            '_legal_logical_ids': {row.ref: row.logical_object_id for row in rows}, '_stack_label': context.stack_label}),
    )


def _complete_committed_return(selection, response, query, actor, refs, identities, label):
    rows = _eligible_return_rows(query, actor, selection)
    count = min(selection.committed_count, len(rows))
    selected = response.get('cards')
    if (
        not count or tuple(refs) != tuple(row.ref for row in rows)
        or dict(identities) != {row.ref: row.logical_object_id for row in rows}
        or not isinstance(selected, (list, tuple)) or len(selected) != count
        or any(type(ref) is not str or ref not in identities for ref in selected)
        or len(set(selected)) != count
    ):
        raise SemanticChoiceError('Choose the required distinct current creature cards from your graveyard')
    return _complete_creature_return_batch(actor, refs, selected, label)


def _complete_creature_return_batch(actor, refs, selected, label):
    chosen = set(selected)
    return SemanticChoiceCompletion(intents=(FrontFaceGraveyardCreatureReturnIntent(
        actor=actor, object_refs=tuple(ref for ref in refs if ref in chosen),
        expected_zones=('graveyard',), destination='battlefield', reason=label, owned_only=True,
        battlefield_controller=PublicBattlefieldController.ACTOR,
    ),))


_PAIR_FIELDS = {"schema_version", "step", "controller", "opponent", "opponent_card", "own_card"}
_PAIR_PREPARED_FIELDS = {"_choice_actor", "_pair_prompt", "_pair_options"}


def _paired_return_state(effect, controller):
    marker = effect.get(RETURN_PAIR_FIELD)
    if (
        set(effect) != {"op", "player", RETURN_PAIR_FIELD} or effect.get("op") != "choose_option"
        or not isinstance(marker, Mapping) or type(marker.get("schema_version")) is not int
        or marker["schema_version"] != 1 or type(controller) is not str or not controller
    ):
        raise SemanticChoiceError("Paired graveyard return requires its exact controller and instruction")
    if set(marker) == {"schema_version"} and effect["player"] == controller:
        return {"step": "initial", "controller": controller, "opponent": None, "opponent_card": None, "own_card": None}
    if set(marker) != _PAIR_FIELDS or marker["controller"] != controller:
        raise SemanticChoiceError("The paired graveyard return continuation changed")
    step, opponent = marker["step"], marker["opponent"]
    if (
        step not in ("own_card", "confirm") or type(opponent) is not str or not opponent or opponent == controller
        or effect["player"] != (opponent if step == "own_card" else controller)
        or step == "own_card" and marker["own_card"] is not None
    ):
        raise SemanticChoiceError("The paired graveyard chooser changed")
    values = {key: marker[key] for key in ("step", "controller", "opponent")}
    for key, owner in (("opponent_card", opponent), ("own_card", controller)):
        raw = marker[key]
        if raw is None:
            values[key] = None
            continue
        try:
            card = PublicZoneMoveObject.from_dict(raw)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if card.owner != owner:
            raise SemanticChoiceError("The original graveyard owner changed")
        values[key] = card
    return values


def _paired_return_stage(state, step):
    controller = state["controller"]
    marker = {
        "schema_version": 1, "step": step, "controller": controller, "opponent": state["opponent"],
        "opponent_card": state["opponent_card"].to_dict() if state["opponent_card"] is not None else None,
        "own_card": state["own_card"].to_dict() if state["own_card"] is not None else None,
    }
    return FrozenMap({"op": "choose_option",
        "player": state["opponent"] if step == "own_card" else controller, RETURN_PAIR_FIELD: marker})


def _public_creature_cards(query, owners):
    refs = frozenset(query.choice_candidate_refs())
    return tuple(sorted(
        (row for row in query.objects(zones=("graveyard",))
         if row.ref in refs and row.owner in owners and "creature" in row.types and not row.token),
        key=lambda row: (row.owner, row.ref),
    ))


def _current_pair_card(query, identity):
    if identity is None or identity.owner not in query.active_seats or identity.ref not in query.choice_candidate_refs():
        return None
    row = query.object(identity.ref, zones=("graveyard",))
    return identity if identity.matches_row(row) and "creature" in row.types and not row.token else None


def _paired_request(effect, context, prompt, mode, options):
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=prompt,
            choice=ScalarChoice(field_name="choice", legal_values=tuple(options)),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": "choose_option",
                "options": [{"id": key, "label": label} for key, (label, _) in options.items()],
            }),
        ),
        continuation_effect=FrozenMap({
            **dict(effect), "_choice_actor": context.actor, "_pair_prompt": mode,
            "_pair_options": {key: card.to_dict() if card is not None else None for key, (_, card) in options.items()},
        }),
    )


def _paired_card_options(rows):
    return {row.ref: (row.printed_name, PublicZoneMoveObject.from_row(row)) for row in rows}


def prepare_paired_graveyard_return(effect, context):
    state = _paired_return_state(effect, context.stack_controller)
    query = context.query
    if context.actor != effect["player"] or state["controller"] not in query.active_seats:
        raise SemanticChoiceError("Paired graveyard return requires its current chooser")
    if state["step"] == "initial":
        opponents = tuple(seat for seat in query.active_seats if seat != context.stack_controller)
        rows = _public_creature_cards(query, opponents)
        if rows:
            return _paired_request(effect, context, "Choose a creature card in an opponent's graveyard.",
                                   "opponent_card", _paired_card_options(rows))
        if opponents:
            return _paired_request(effect, context, "Choose the opponent who will choose your creature card.",
                                   "opponent", {seat: (seat, None) for seat in opponents})
    elif state["step"] == "own_card":
        rows = _public_creature_cards(query, (context.stack_controller,)) if context.actor in query.active_seats else ()
        if rows:
            return _paired_request(effect, context, "Choose a creature card in the resolving controller's graveyard.",
                                   "own_card", _paired_card_options(rows))
        return SemanticChoicePreparation(None, FrozenMap(effect),
            auto_continue=AutoContinue("The second selection has no eligible card",
                prepend_effects=(_paired_return_stage(state, "confirm"),)))
    elif any(_current_pair_card(query, state[key]) for key in ("opponent_card", "own_card")):
        return _paired_request(effect, context, "Return the chosen creature cards under their owners' control?",
            "confirm", {"return": ("Return the chosen cards", None), "decline": ("Leave them in their graveyards", None)})
    return SemanticChoicePreparation(None, FrozenMap(effect),
        auto_continue=AutoContinue("No chosen creature card remains to return"))


def complete_paired_graveyard_return(continuation, response, query):
    effect = continuation.effect
    controller = continuation.semantic_frame.controller
    state = _paired_return_state({key: value for key, value in effect.items() if key not in _PAIR_PREPARED_FIELDS}, controller)
    actor, mode, options = effect.get("_choice_actor"), effect.get("_pair_prompt"), effect.get("_pair_options")
    selected = response.get("choice")
    valid_modes = {"initial": ("opponent", "opponent_card"), "own_card": ("own_card",), "confirm": ("confirm",)}
    if (
        actor != effect["player"] or actor not in query.active_seats or mode not in valid_modes[state["step"]]
        or not isinstance(options, Mapping) or type(selected) is not str or selected not in options
    ):
        raise SemanticChoiceError("Choose a currently authorized public option")
    record = RecordChoiceIntent(actor=actor, event_code="semantic.option.chosen",
        message=f"{actor} chose {selected}.", details=FrozenMap({"stack": continuation.stack_ref, "choice": selected}))
    if mode == "opponent":
        opponents = tuple(seat for seat in query.active_seats if seat != controller)
        if (selected not in opponents or options[selected] is not None
                or _public_creature_cards(query, opponents)):
            raise SemanticChoiceError("An eligible opponent creature card must be chosen when there is one")
        state["opponent"] = selected
        return SemanticChoiceCompletion(intents=(record,), repeat_effect=_paired_return_stage(state, "own_card"))
    if mode in ("opponent_card", "own_card"):
        try:
            card = PublicZoneMoveObject.from_dict(options[selected])
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if (card.ref != selected or (card.owner == controller) != (mode == "own_card")
                or _current_pair_card(query, card) is None):
            raise SemanticChoiceError("The chosen creature card is no longer eligible for its original role")
        state[mode] = card
        if mode == "opponent_card":
            state["opponent"] = card.owner
        next_step = "own_card" if mode == "opponent_card" else "confirm"
        return SemanticChoiceCompletion(intents=(record,), repeat_effect=_paired_return_stage(state, next_step))
    if selected not in ("return", "decline") or options[selected] is not None:
        raise SemanticChoiceError("Choose whether to return the original creature cards")
    cards = tuple(card for key in ("opponent_card", "own_card")
                  if (card := _current_pair_card(query, state[key])) is not None)
    effects = (FrozenMap(paired_graveyard_return_move(cards)),) if selected == "return" and cards else ()
    return SemanticChoiceCompletion(intents=(record,), prepend_effects=effects)


def _each_graveyard_rows(query):
    from ..object_query import object_matches_query
    from ..rules.graveyard_return_choices import EACH_GRAVEYARD_RETURN_QUERY

    refs = frozenset(query.choice_candidate_refs())
    return tuple(PublicZoneMoveObject.from_row(row) for row in sorted(
        (row for row in query.objects(zones=("graveyard",)) if row.ref in refs
         and row.owner in query.active_seats and object_matches_query(row, EACH_GRAVEYARD_RETURN_QUERY)),
        key=lambda row: (row.owner, row.ref),
    ))


def prepare_each_graveyard_return(effect, context):
    from ..rules.graveyard_return_choices import EACH_GRAVEYARD_RETURN_FIELD, each_graveyard_return_effect

    if (context.actor != context.stack_controller
            or effect != {**each_graveyard_return_effect(), "player": context.actor}
            or type(effect[EACH_GRAVEYARD_RETURN_FIELD]) is not int):
        raise SemanticChoiceError("Each graveyard choice requires the spell's resolving controller")
    rows = _each_graveyard_rows(context.query)
    if not rows:
        return SemanticChoicePreparation(
            request=None, continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue("No eligible cards in the current graveyards"),
        )
    owners = tuple(dict.fromkeys(row.owner for row in rows))
    groups = {owner: [row.ref for row in rows if row.owner == owner] for owner in owners}
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Choose one creature or planeswalker card from each graveyard with an eligible card.",
            choice=ObjectChoice("cards", tuple(row.ref for row in rows), ("graveyard",),
                                minimum=len(owners), maximum=len(owners)),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_option",
                "objects": [{"id": row.ref, "owner": row.owner,
                             "name": context.query.object(row.ref, zones=("graveyard",)).printed_name}
                            for row in rows], "graveyard_groups": groups}),
        ),
        continuation_effect=FrozenMap({**effect, "_each_graveyard_rows": [row.to_dict() for row in rows]}),
    )


def complete_each_graveyard_return(continuation, response, query):
    from ..rules.graveyard_return_choices import EACH_GRAVEYARD_RETURN_FIELD, each_graveyard_return_effect, each_graveyard_return_move

    effect = dict(continuation.effect)
    actor = continuation.semantic_frame.controller
    snapshot = effect.pop("_each_graveyard_rows", None)
    if (effect != {**each_graveyard_return_effect(), "player": actor}
            or type(effect[EACH_GRAVEYARD_RETURN_FIELD]) is not int
            or actor not in query.active_seats or not isinstance(snapshot, (tuple, list))):
        raise SemanticChoiceError("Each graveyard choice lost its resolving controller")
    rows = _each_graveyard_rows(query)
    retained = tuple(PublicZoneMoveObject.from_dict(row) for row in snapshot)
    if rows != retained:
        raise SemanticChoiceError("The public graveyard candidates changed")
    refs = response.get("cards")
    by_ref = {row.ref: row for row in rows}
    if (set(response) - {"cards", "action_id", "action", "choice_schema", "label"}
            or not isinstance(refs, (tuple, list))
            or any(type(ref) is not str or ref not in by_ref for ref in refs)):
        raise SemanticChoiceError("Choose one offered card per graveyard")
    owners = {row.owner for row in rows}
    selected = tuple(by_ref[ref] for ref in refs)
    if len(selected) != len(owners) or {row.owner for row in selected} != owners:
        raise SemanticChoiceError("Choose exactly one eligible card per graveyard")
    move = each_graveyard_return_move(
        tuple(sorted(selected, key=lambda row: row.owner)), stack_ref=continuation.stack_ref,
    )
    return SemanticChoiceCompletion(prepend_effects=(FrozenMap(move),))
