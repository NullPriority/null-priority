"""Pinned target exile followed by simultaneous copy creation for other players."""
from collections.abc import Mapping
from dataclasses import dataclass
from _quorune_rules_native import native_exile_copy_recipients, native_exile_copy_shape
from ..util import stable_json
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.intents import ExilePermanentIntent
from ..semantic_runtime.token_creation_intent import DistributedTokenCreationIntent

MARKER = 'exile_distributed_copy_version'
COPY_OPERATION = 'create_distributed_exile_copies'
CAPABILITY = 'permanent.exile.distributed_other_player_copies'
MECHANIC = 'exile-distributed-copies'
CONTEXT = 'exile_distributed_copy_receipt'
DEPENDENCIES = (CAPABILITY, 'permanent.exile.effect', 'target.revalidate_resolution',
                'zone.change.destination_replacement', 'token.creation.fixed_copy', 'token.creation.fixed_distributed')


def target_schema():
    from ..compiler.direct_target import direct_permanent_target_spec
    return direct_permanent_target_spec('target nonland permanent').to_target_schema()


def exile_effect():
    return {'op': 'exile_permanent', 'card': '$target.0', MARKER: 1}


def followup_effect(actor):
    return {'op': COPY_OPERATION, 'schema_version': 1, 'controller': actor}


def node_capabilities(effects, schema, mechanics):
    if not native_exile_copy_shape(stable_json(thaw_value(effects)), stable_json([exile_effect()]),
            stable_json(thaw_value(schema)), stable_json(target_schema()), list(mechanics)):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    marked = any(MARKER in effect for effect in program.effects)
    if not marked and MECHANIC not in program.coverage and CAPABILITY not in getattr(program, 'capability_dependencies', ()):
        return ()
    owned = node_capabilities(program.effects, program.target_schema, program.coverage)
    if (not owned or (program.event, program.active_zone) != ('resolve', 'stack')
            or not program.ability_id.startswith('spell:') or program.event_condition is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError('Distributed exile copies require their original resolving targeted spell')
    return owned


def is_closed_distributed_exile_copy_program(program):
    try:
        required = runtime_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class ExileDistributedCopyIntent(ExilePermanentIntent):
    stack_ref: str = ''
    def __post_init__(self):
        ExilePermanentIntent.__post_init__(self)
        if type(self.stack_ref) is not str or not self.stack_ref:
            raise ValueError('Exile copies require the original resolving spell')


@dataclass(frozen=True, slots=True)
class DistributedExileCopiesIntent(DistributedTokenCreationIntent):
    pass


def _original_program(host, item, actor, ref):
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.ref != ref or item.controller != actor or item.kind not in {'spell', 'spell_copy'}
            or item.context.get('currently_resolving') is not True or program is None
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError('Exile copies require the trusted original resolving spell')
    try:
        required = runtime_dependencies(program)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not required or not set(required) <= set(program.capability_dependencies):
        raise GameRuleError('Exile copies lost their original authority')
    return program


def commit_exile_distributed_copy(host, intent):
    from ..permanent_exile import exile_permanent
    from ..token_creation import token_copy_snapshot
    from .committed_quantity_followups import CommittedQuantityFollowup

    item = host.state.stack[-1] if host.state.stack else None
    _original_program(host, item, intent.actor, intent.stack_ref)
    if item.context.get('targets_revalidated') is not True or tuple(item.targets) != (intent.object_ref,):
        raise GameRuleError('Exile copies require the single revalidated original target')
    target = host._resolve_object(intent.actor, intent.object_ref, zones={'battlefield'})
    saved = item.context.get('target_snapshots', {}).get(intent.object_ref)
    if (not isinstance(saved, Mapping) or saved.get('object_id') != target.object_id
            or saved.get('zone_change_counter') != target.zone_change_counter):
        raise GameRuleError('Exile copies lost the announced permanent incarnation')
    captured = {'ref': target.ref, 'object_id': target.object_id, 'logical_object_id': target.logical_object_id,
                'controller': target.controller, 'snapshot': token_copy_snapshot(host, target)}
    exile_permanent(host, intent.object_ref, actor=intent.actor, reason=intent.reason,
                    replacement_selections=intent.replacement_selections)
    item.context[CONTEXT] = captured
    return CommittedQuantityFollowup((FrozenMap(followup_effect('$controller')),))


def commit_distributed_exile_copies(host, intent):
    from ..token_creation import create_distributed_tokens
    item = host.state.stack[-1] if host.state.stack else None
    _original_program(host, item, intent.actor, intent.stack_ref)
    receipt = item.context.get(CONTEXT)
    if (not isinstance(receipt, Mapping) or set(receipt) != {'ref', 'object_id', 'logical_object_id', 'controller', 'snapshot'}
            or not isinstance(receipt['snapshot'], Mapping) or type(receipt['ref']) is not str
            or not receipt['ref'] or type(receipt['controller']) is not str):
        raise GameRuleError('Distributed copies require their sealed original target values')
    announced = item.context.get('target_snapshots', {}).get(receipt['ref'])
    if (not isinstance(announced, Mapping) or announced.get('object_id') != receipt['object_id']
            or type(announced.get('zone_change_counter')) is not int
            or receipt['logical_object_id'] != f"{receipt['object_id']}@{announced['zone_change_counter']}"):
        raise GameRuleError('Distributed copies lost their originally announced incarnation')
    recipients = native_exile_copy_recipients(list(host.apnap_order()), receipt['controller'])
    return create_distributed_tokens(host, recipients, token={'name': '', 'quantity': 1, 'characteristics': {}},
        stack_ref=f'{intent.stack_ref}:{intent.instruction_pointer}', reason=intent.reason,
        replacement_selections=thaw_value(intent.replacement_selections),
        copy_of=receipt['ref'], copy_snapshot=thaw_value(receipt['snapshot']))
