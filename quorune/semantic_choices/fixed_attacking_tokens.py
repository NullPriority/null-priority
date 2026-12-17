"""Ordinary fixed creature definitions with individually chosen combat entry."""
from dataclasses import dataclass
from collections.abc import Mapping

from ..replacement.immutable import FrozenMap
from ..rules.attacking_token_results import (ATTACKING_TOKEN_OPERATION, ATTACKING_TOKEN_CAPABILITY,
    ATTACKER_CONTROLLER_TOKEN_VERSION, attacking_token_result_closure)
from ..rules.targeted_attack_die_copy import is_rolled_attacking_copy, validate_attacking_copy
from ..semantic_runtime.intents import CreateTokenIntent
from .model import AutoContinue, SemanticChoiceCompletion, SemanticChoiceError, SemanticChoicePreparation
from .token_destination_plans import prepare_attacking_destinations, complete_attacking_destinations


def _validate_effect(effect, actor, query):
    public = {key: value for key, value in effect.items() if key != '_replacement_selections'}
    if public.get('player') != actor or not isinstance(effect.get('_replacement_selections', ()), (list, tuple)):
        raise SemanticChoiceError('Fixed attacking token principal or replacements are malformed')
    try:
        if public.get("token_entry_version") == 7:
            row = query.object(public["copy_of"], zones=("battlefield",))
            if (not query.attacking_token_entry_allowed or row is None or row.controller != actor
                    or row.phased_out or not row.token or "creature" not in row.types
                    or type(public["quantity"]) is not int or type(public["token_entry_version"]) is not int
                    or public["tapped"] is not True or public != {
                        "op": ATTACKING_TOKEN_OPERATION, "token_entry_version": 7, "player": actor,
                        "quantity": 1, "tapped": True, "copy_of": row.ref,
                        "populate_identity": row.logical_object_id,
                    }):
                raise SemanticChoiceError("Attacking populate token changed")
            return
        if is_rolled_attacking_copy(public):
            validate_attacking_copy(public, actor)
            return
        if effect.get('token_entry_version') == 4:
            from ..rules.attacking_entry_copy import validate_materialized
            validate_materialized(public, actor)
            return
        public['player'] = '$context.controller' if effect.get("token_entry_version") == ATTACKER_CONTROLLER_TOKEN_VERSION else '$controller'
        from ..rules.source_counter_attacking_tokens import source_counter_attacking_token_closure, uses_source_counter_attacking_tokens

        if uses_source_counter_attacking_tokens(public):
            source_counter_attacking_token_closure(public, resolved=True)
        else:
            attacking_token_result_closure(public)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class FixedAttackingTokenDestinationHandler:
    operation: str = ATTACKING_TOKEN_OPERATION
    handler_id: str = 'choice.token.fixed-attacking-destinations.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('CR 111.2', 'CR 506.3b', 'CR 508.4', 'CR 614.16')
    capability_dependencies: tuple[str, ...] = (ATTACKING_TOKEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ('player', 'quantity', 'name', 'characteristics',
        'tapped', 'token_entry_version', '_choice_actor', '_token_ids', '_destinations',
        '_stack_label', '_preview_specs', '_outside_combat', 'token_cleanup', '_token_cleanup_plan',
        'opponent_scope', '_opponents', '_opponent_by_token', '_assignments',
        '_current_opponent', '_pending_token_ids', 'copy_of', 'copy_snapshot', 'populate_identity')
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ('prompt', 'destinations',
        'legal_actions.choice_schema.legal_refs', 'legal_actions.choice_schema.legal_values')
    mutation_path: tuple[str, ...] = ('CreateTokenIntent through replacement-aware token creation',)
    replay_fixture: str = 'ordinary-fixed-attacking-token-results'
    test_modules: tuple[str, ...] = ('tests.test_attacking_token_results',)

    def prepare(self, effect, context):
        if effect.get('token_entry_version') == 3:
            from .per_opponent_attacking_tokens import prepare_per_opponent_tokens
            return prepare_per_opponent_tokens(effect, context)
        _validate_effect(effect, context.actor, context.query)
        plan = None
        if effect.get('token_entry_version') == 2:
            from ..created_token_cleanup import CreatedTokenCleanupPlan
            from ..created_token_cleanup_model import CreatedTokenCleanupSpec
            source = context.query.resolution_source
            if source is None or source.stack_ref != context.stack_ref:
                raise SemanticChoiceError('Temporary attacking tokens require their resolving source')
            plan = CreatedTokenCleanupPlan(CreatedTokenCleanupSpec.from_dict(effect['token_cleanup']), source)
            effect = {**dict(effect), '_token_cleanup_plan': plan.to_dict()}
        if not context.query.attacking_token_entry_allowed and effect.get('token_entry_version') == 4:
            return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason='the trigger controller is not attacking'))
        if not context.query.attacking_token_entry_allowed and is_rolled_attacking_copy(effect):
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                preparation_intents=(CreateTokenIntent(
                    actor=context.actor, controller=context.actor, name="", quantity=1, tapped=True,
                    copy_of=effect["copy_of"], copy_snapshot=FrozenMap(effect["copy_snapshot"]),
                    reason=str(context.stack_label or "Token creation"),
                    replacement_selections=tuple(effect.get("_replacement_selections", ())),
                ),),
                auto_continue=AutoContinue(reason="The token enters tapped without a combat assignment."),
            )
        if not context.query.attacking_token_entry_allowed:
            return SemanticChoicePreparation(request=None,
                continuation_effect=FrozenMap({**dict(effect), '_choice_actor': context.actor,
                    '_outside_combat': True, '_stack_label': context.stack_label}),
                preparation_intents=(CreateTokenIntent(actor=context.actor, controller=context.actor,
                    name=effect['name'], quantity=effect['quantity'], tapped=effect['tapped'],
                    token_cleanup=plan, characteristics=FrozenMap(effect['characteristics']),
                    reason=str(context.stack_label or 'Token creation'),
                    replacement_selections=tuple(effect.get('_replacement_selections', ()))),),
                auto_continue=AutoContinue(reason='controller is not an attacking player'))
        return prepare_attacking_destinations(effect, context, operation=self.operation,
            label='entering', prefix='attacking')

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if effect.get('token_entry_version') == 3:
            from .per_opponent_attacking_tokens import complete_per_opponent_tokens
            return complete_per_opponent_tokens(continuation, response, query)
        if set(effect) & {'opponent_scope', '_opponents', '_opponent_by_token', '_assignments',
                '_current_opponent', '_pending_token_ids'}:
            raise SemanticChoiceError('Version-one/two token continuation contains per-opponent fields')
        actor = effect.get('_choice_actor')
        if (set(effect) - {'op', '_replacement_selections'} - set(self.continuation_fields)
                or actor not in query.active_seats):
            raise SemanticChoiceError('Fixed attacking token continuation has unknown fields or principal')
        base = {key: value for key, value in effect.items() if not key.startswith('_')}
        _validate_effect(base, actor, query)
        plan = None
        if effect.get('token_entry_version') == 2:
            from ..created_token_cleanup import CreatedTokenCleanupPlan
            try:
                plan = CreatedTokenCleanupPlan.from_dict(effect.get('_token_cleanup_plan'))
                if (plan.spec.to_dict() != dict(effect['token_cleanup']) or plan.source.stack_ref != continuation.stack_ref
                        or query.resolution_source is None or plan.source.to_dict() != query.resolution_source.to_dict()):
                    raise ValueError('Cleanup source or instruction changed during continuation')
            except (ValueError, TypeError, KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
        elif '_token_cleanup_plan' in effect:
            raise SemanticChoiceError('Version-one attacking tokens do not contain typed cleanup')
        if effect.get('_outside_combat') is True:
            if query.attacking_token_entry_allowed or not isinstance(response, Mapping) or response:
                raise SemanticChoiceError('Noncombat token continuation is stale or malformed')
            return SemanticChoiceCompletion(intents=(CreateTokenIntent(actor=actor, controller=actor,
                name=effect['name'], quantity=effect['quantity'], tapped=effect['tapped'],
                token_cleanup=plan,
                characteristics=FrozenMap(effect['characteristics']),
                reason=str(effect.get('_stack_label') or 'Token creation'),
                replacement_selections=tuple(effect.get('_replacement_selections', ()))),))
        if not query.attacking_token_entry_allowed:
            raise SemanticChoiceError('Attacking token continuation is outside combat')
        return complete_attacking_destinations(effect, response, query, name=effect.get('name', ''),
            tapped=effect['tapped'], sacrifice=False, label='Entering', token_cleanup=plan)
