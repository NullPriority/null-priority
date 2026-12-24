"""Opponent poison qualification over the canonical private library exile owner."""
from collections.abc import Mapping
from _quorune_rules_native import native_poison_private_exile_owners
from ..continuous_effect_state import ResolutionEffectSource
from ..controller_creature_keyword_absence import is_controller_end_step_schedule
from ..errors import GameRuleError
from ..opponent_library_exile_model import (
    EACH_OPPONENT_TOP_EXILE_CAPABILITY, EACH_OPPONENT_TOP_EXILE_OPERATION, POISON_PRIVATE_TOP_EXILE_VERSION as VERSION,
    poison_private_top_exile_effect as effect,
)
from ..replacement.immutable import FrozenMap, thaw_value
from .private_opponent_top_exile import FIELD, PrivateTopExileBatch
from ..opponent_library_exile_model import PRIVATE_BOTTOM_CAPABILITY, PRIVATE_BOTTOM_VERSION, private_bottom_effect

BOTTOM_DEPENDENCIES = (PRIVATE_BOTTOM_CAPABILITY, EACH_OPPONENT_TOP_EXILE_CAPABILITY, 'mana.spending.as_though',
                       'zone.change.destination_replacement', 'trigger.placement.apnap')

CAPABILITY = 'library.exile.poisoned_opponents_top_private_play'
MECHANIC = 'fixed-each-opponent-library-top-exile'
DEPENDENCIES = (CAPABILITY, 'library.exile.each_opponent_top',
    'mana.spending.as_though', 'zone.change.destination_replacement', 'trigger.placement.apnap')


def node_capabilities(effects, schema, mechanics):
    if (MECHANIC not in mechanics or len(effects) != 1 or schema is not None
            or type(effects[0].get('schema_version')) is not int or FrozenMap(effects[0]) != FrozenMap(effect())):
        return ()
    return DEPENDENCIES


def runtime_dependencies(program):
    return _scheduled_dependencies(program, VERSION, CAPABILITY, node_capabilities)


def bottom_dependencies(program):
    def required(effects, schema, mechanics):
        if (MECHANIC in mechanics and len(effects) == 1 and schema is None
                and type(effects[0].get('schema_version')) is int
                and FrozenMap(effects[0]) == FrozenMap(private_bottom_effect())):
            return BOTTOM_DEPENDENCIES
        return ()
    return _scheduled_dependencies(program, PRIVATE_BOTTOM_VERSION, PRIVATE_BOTTOM_CAPABILITY, required)


def _scheduled_dependencies(program, version, capability, requirements):
    marked = any(value.get('op') == EACH_OPPONENT_TOP_EXILE_OPERATION and value.get('schema_version') == version
                 for value in program.effects)
    if not marked and capability not in getattr(program, 'capability_dependencies', ()):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    required = requirements(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ('step.begin','battlefield')
            or not is_controller_end_step_schedule(program.event_condition) or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None or not program.ability_id.startswith('trigger:')
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Private library exile requires the original own end-step trigger')
    return required


def poisoned_top_changes(host, actor):
    order = tuple(host.apnap_order())
    from ..team import TeamLedger

    ledger = TeamLedger.read(host.state)
    seats = native_poison_private_exile_owners(
        actor, [(seat, ledger.value(host.state, seat, "poison")) for seat in order],
    )
    changes = []
    for seat in seats:
        if not ledger.are_opponents(actor, seat):
            continue
        library = host.state.players[seat].zones['library']
        if not library:
            continue
        card = host.state.cards.get(library[-1])
        if card is None or card.zone != 'library' or card.owner != seat or not card.is_card_object:
            raise GameRuleError('Poison-qualified library top lost its original owned card')
        changes.append((card.object_id, 'exile'))
    return tuple(changes)


class PoisonPrivateTopBatch(PrivateTopExileBatch):
    selections = staticmethod(poisoned_top_changes)
    dependencies = staticmethod(runtime_dependencies)
    permission_version = 2

    def validate(self, host, changes):
        item = next((item for item in host.state.stack if item.ref == self.source.stack_ref), None)
        if (item is None or item.kind not in {'triggered_ability','triggered_ability_copy'}
                or item.controller != self.viewer or self.viewer not in host.active_seats
                or item.context.get('currently_resolving') is not True or item.targets
                or item.source_object_id != self.source.object_id
                or item.context.get('source_logical_object_id') != self.source.logical_object_id
                or tuple(changes) != self.selections(host, self.viewer)):
            raise GameRuleError('Private exile requires its original resolving library batch')
        program = host.semantics.get(item.semantic_key)
        if program is None or not host.semantic_program_is_current_trusted(program):
            raise GameRuleError('Poison-qualified private exile lost its trusted trigger')
        try:
            required = self.dependencies(program)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        if not required or not set(required) <= set(program.capability_dependencies):
            raise GameRuleError('Poison-qualified private exile lost its exact authority')

    def grant_committed(self, card):
        PrivateTopExileBatch.grant_committed(self, card)
        raw = card.annotations.get(FIELD)
        if isinstance(raw, dict) and card.zone == 'exile' and card.face_down:
            raw['schema_version'] = self.permission_version


class PrivateBottomBatch(PoisonPrivateTopBatch):
    dependencies = staticmethod(bottom_dependencies)
    permission_version = 5

    @staticmethod
    def selections(host, actor):
        from .private_opponent_top_exile import library_top_changes
        return tuple(library_top_changes(host, actor, bottom=True))


def apply_poison_private_exile(host, instruction, *, actor, reason):
    from ..zone_transitions import ZoneTransitionOwner
    raw = {key:value for key,value in instruction.items() if key not in {'reason','_runtime_source'}}
    bottom = raw.get('schema_version') == PRIVATE_BOTTOM_VERSION
    expected = private_bottom_effect(actor) if bottom else effect(actor)
    if type(raw.get('schema_version')) is not int or FrozenMap(raw) != FrozenMap(expected):
        raise GameRuleError('Private library exile instruction changed')
    source = ResolutionEffectSource.from_effect(instruction)
    batch = (PrivateBottomBatch if bottom else PoisonPrivateTopBatch)(actor, source)
    changes = batch.selections(host, actor)
    batch.validate(host, changes)
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(changes, reason=reason, private_top_exile=batch)
    return sum(card.zone == 'exile' for card in moved)
