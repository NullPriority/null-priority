"""Result-bound discard preparation followed by ordinary drawing."""
from dataclasses import dataclass
from ..discard_result_model import (DISCARD_GRAVEYARD_ORDER_FIELD, DISCARD_RESULT_CAPABILITY, DISCARD_RESULT_OPERATION,
    DISCARD_TYPES_VERSION, DISCARD_TYPES_OFFER, DISCARD_TYPES_SELECTED, DiscardTypeSpirits,
    EVENT_PLAYER_DISCARD_RESULT_VERSION, DiscardWholeHandsResultIntent, IntentResultPlayerDraws, ReducedDiscardResultDraws,
    SELECTED_LAND_DISCARD_RESULT_VERSION, SELECTED_LAND_DISCARD_FIELD, SelectedLandDiscardCounterDraws,
    event_discard_player_departed, is_ordered_group_discard, is_ordered_opponents_discard,
    ordered_group_discard_players, validate_discard_draw)
from ..replacement.immutable import FrozenMap
from .model import ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError
from .model import automatic_preparation, requested_preparation


def _discard_type_choice(members, count):
    required = min(count, len(members))
    return ObjectChoice(
        "cards", tuple(sorted(row["ref"] for row in members)), zones=("hand",),
        minimum=required, maximum=required, visibility="actor_private", owner_relation="actor",
    )


def _prepare_discard_types(effect, context):
    from .library_and_hand import _private_cards

    actor = context.actor
    hands = context.query.discard_hand_inputs
    if (actor != context.stack_controller or not hands or set(hands) != {actor}
            or DISCARD_TYPES_OFFER in effect):
        raise SemanticChoiceError("Discarded types require the resolving controller's resulting hand")
    members = hands[actor]
    if DISCARD_TYPES_SELECTED in effect:
        if tuple(effect[DISCARD_TYPES_SELECTED]) != members:
            raise SemanticChoiceError("The retained discard selection changed")
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=DiscardWholeHandsResultIntent(
                actor, (actor,), hands, context.stack_label, require_graveyard_order=True, selected_types=True,
                discard_effect_origin=context.query.discard_effect_origin,
            ),
            player_draws_from_result=DiscardTypeSpirits(0, "own"),
            reason="Create Spirits for the distinct card types actually discarded",
        )
    if not members or not effect["count"]:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect), reason="No cards to discard",
        )
    rows = sorted(context.query.objects(zones=("hand",), owner=actor), key=lambda row: row.ref)
    if {row.ref for row in rows} != {member["ref"] for member in members}:
        raise SemanticChoiceError("The offered hand differs from the authoritative discard membership")
    return requested_preparation(
        prompt=effect["prompt"],
        choice=_discard_type_choice(members, effect["count"]),
        public_context=FrozenMap({
            "operation": effect["op"], "stack": context.stack_ref, "cards": _private_cards(rows),
        }),
        continuation_effect=FrozenMap({**effect, DISCARD_TYPES_OFFER: members}),
    )


def _complete_discard_types(continuation, response, query):
    effect = dict(continuation.effect)
    actor = continuation.semantic_frame.controller
    try:
        validate_discard_draw(effect)
        offered = effect.pop(DISCARD_TYPES_OFFER)
        origin = query.discard_effect_origin
        if (actor != effect["actor"] or origin is None or origin.controller != actor
                or origin.stack_ref != continuation.stack_ref or origin.kind not in {"spell", "spell_copy"}
                or FrozenMap({actor: offered}) != query.discard_hand_inputs):
            raise ValueError("Discard source or hand changed")
        choice = _discard_type_choice(offered, effect["count"])
        selected = response.get("cards")
        if (set(response) - {"cards", "action", "action_id", "choice_schema"}
                or response.get("action", "choose") != "choose"
                or not isinstance(selected, (tuple, list)) or len(selected) != choice.minimum
                or any(type(ref) is not str or ref not in choice.legal_refs for ref in selected)
                or len(set(selected)) != len(selected)
                or "choice_schema" in response and FrozenMap(response["choice_schema"]) != FrozenMap(choice.choice_schema())):
            raise ValueError("Choose exactly the offered number of different hand cards")
        members = tuple(row for row in offered if row["ref"] in selected)
    except (KeyError, ValueError, TypeError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return SemanticChoiceCompletion(repeat_effect=FrozenMap({**effect, DISCARD_TYPES_SELECTED: members}))


@dataclass(frozen=True, slots=True)
class DiscardResultDrawHandler:
    operation: str = DISCARD_RESULT_OPERATION
    handler_id: str = 'choice.hand.discard-result-draw.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('701.9a', '701.9c', '608.2c', '608.2e', '121.2', '121.2c')
    capability_dependencies: tuple[str, ...] = (DISCARD_RESULT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ('actor', 'players', 'reduction', 'offset')
    private_data: tuple[str, ...] = ('DiscardWholeHandsResultIntent.hands',)
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ('rules.discard_results.execute_discard_result', 'semantic_choices.intent_host.move_objects_simultaneously_intent')
    replay_fixture: str = 'whole-hand-discard-results'
    test_modules: tuple[str, ...] = ('tests.test_discard_results', 'tests.test_discard_result_native')

    def prepare(self, effect, context):
        if DISCARD_GRAVEYARD_ORDER_FIELD in effect and is_ordered_group_discard(effect):
            from .discard_graveyard_order import prepare_next_opponents_discard_order

            return prepare_next_opponents_discard_order(effect, context)
        try:
            validate_discard_draw(effect)
            if effect['actor'] != context.actor:
                raise ValueError('Discard-result controller changed')
            if effect["schema_version"] == DISCARD_TYPES_VERSION:
                return _prepare_discard_types(effect, context)
            if event_discard_player_departed(effect, seats=context.query.seats, active_seats=context.query.active_seats):
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason='The affected player is no longer in the game',
                )
            order = context.query.apnap_order
            if not order or len(order) != len(set(order)) or set(order) != set(context.query.active_seats):
                raise ValueError('Discard-result APNAP order is unavailable')
            ordered_group = is_ordered_group_discard(effect)
            players = (ordered_group_discard_players(effect, order) if ordered_group else
                       tuple(order) if effect['players'] == 'all' else tuple(effect['players']))
            if any(player not in context.query.active_seats for player in players):
                raise ValueError('Discard-result player is unavailable')
            selected_lands = effect['schema_version'] == SELECTED_LAND_DISCARD_RESULT_VERSION
            if selected_lands and SELECTED_LAND_DISCARD_FIELD not in effect:
                return self._prepare_land_selection(effect, context)
            hands = context.query.discard_hand_inputs
            if hands is None:raise ValueError('Authoritative discard membership was not materialized')
            intent = DiscardWholeHandsResultIntent(
                context.actor, players, hands, context.stack_label,
                require_graveyard_order=ordered_group or selected_lands
                    or effect["schema_version"] in (EVENT_PLAYER_DISCARD_RESULT_VERSION, 9),
                selected_lands=selected_lands,
                discard_effect_origin=getattr(context.query, "discard_effect_origin", None),
            )
        except (ValueError, TypeError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if ordered_group:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=intent,
                reason="The ordered opponent hands were discarded"
                    if is_ordered_opponents_discard(effect) else "The accepting players discarded their hands",
            )
        binding = (SelectedLandDiscardCounterDraws if selected_lands
                   else ReducedDiscardResultDraws if effect['schema_version'] == 2 else IntentResultPlayerDraws)
        if effect['schema_version'] == 9:
            from ..discard_result_model import RedDiscardDraws
            binding = RedDiscardDraws
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intent=intent,
            reason='Selected lands committed before counters and draws' if selected_lands
                else 'Whole-hand discard committed before result-bound draws',
            player_draws_from_result=binding(0, effect['reduction'], effect['offset']),
        )

    def _prepare_land_selection(self, effect, context):
        from .library_and_hand import _private_cards

        rows = tuple(sorted(
            (row for row in context.query.objects(zones=('hand',), owner=context.actor) if 'land' in row.types),
            key=lambda row: row.ref,
        ))
        if not rows:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason='No legal land card can be discarded',
            )
        return requested_preparation(
            prompt='Choose any number of land cards to discard.',
            choice=ObjectChoice('cards', tuple(row.ref for row in rows), zones=('hand',),
                minimum=0, maximum=len(rows), optional=True, visibility='actor_private', owner_relation='actor'),
            public_context=FrozenMap({'operation': self.operation, 'stack': context.stack_ref,
                'cards': _private_cards(rows)}),
            continuation_effect=FrozenMap(effect),
        )

    def _complete_land_selection(self, continuation, response, query):
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        selected = response.get('cards', ())
        if (effect['actor'] != actor or not isinstance(selected, (list, tuple))
                or any(type(ref) is not str or not ref for ref in selected) or len(set(selected)) != len(selected)):
            raise SemanticChoiceError('The private land selection is malformed')
        if not selected:
            return SemanticChoiceCompletion()
        eligible = {row.ref for row in query.objects(zones=('hand',), owner=actor) if 'land' in row.types}
        snapshot = query.discard_hand_inputs
        members = {} if snapshot is None else {member['ref']: member for member in snapshot[actor]}
        if any(ref not in eligible or ref not in members for ref in selected):
            raise SemanticChoiceError('A selected card is outside the current retained land choice')
        ordered = tuple(sorted((members[ref] for ref in selected), key=lambda row: row['object_id']))
        return SemanticChoiceCompletion(repeat_effect=FrozenMap({**effect, SELECTED_LAND_DISCARD_FIELD: ordered}))


    def complete(self, continuation, response, query):
        if DISCARD_GRAVEYARD_ORDER_FIELD in continuation.effect:
            from .discard_graveyard_order import complete_discard_graveyard_order

            return complete_discard_graveyard_order(continuation, response, query)
        if continuation.effect.get("schema_version") == DISCARD_TYPES_VERSION:
            return _complete_discard_types(continuation, response, query)
        if (continuation.effect.get('schema_version') == SELECTED_LAND_DISCARD_RESULT_VERSION
                and SELECTED_LAND_DISCARD_FIELD not in continuation.effect):
            return self._complete_land_selection(continuation, response, query)
        raise SemanticChoiceError('Discard-result instructions do not request a subset')
