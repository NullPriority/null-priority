"""Controller's live Protection from each opponent via the typed Protection owner."""
from dataclasses import dataclass
from typing import Mapping
from _quorune_rules_native import native_opponent_player_protection_body, native_opponent_protection_seats
from ..ability_fragments import ProtectionQualityKind, ProtectionSpec, StaticComponentSpec, ability_fragment_to_dict
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.context import SemanticNodeError

CAPABILITY = 'protection.player.from_each_opponent'
HANDLER = 'ability.static.controller-opponent-protection.v1'
TEMPLATE = 'controller-protection-from-opponent-players-v1'
DEPENDENCIES = (CAPABILITY, 'protection.typed.debt', 'target.revalidate_resolution')


def descriptor():
    return {'handler_id': HANDLER, 'schema_version': 1, 'event': 'characteristics.evaluate'}


def compiler_component(text):
    if native_opponent_player_protection_body(' '.join(text.split())):
        return TEMPLATE, descriptor(), DEPENDENCIES
    return None


@dataclass(frozen=True, slots=True)
class OpponentPlayerProtectionHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = 'ability.static.controller_opponent_protection'
    event: str = 'characteristics.evaluate'
    rule_references: tuple[str, ...] = ('109.5', '611.3a', '702.16', '704.5m')
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, value):
        if (not isinstance(value, Mapping) or type(value.get('schema_version')) is not int
                or FrozenMap(value) != FrozenMap(descriptor())):
            raise SemanticNodeError('Opponent player Protection requires its closed current component')
        return value

    def lower(self, value, context):
        self.validate(value)
        return ()


def runtime_dependencies(program):
    marked = [item for item in program.handlers if item.get('handler_id') == HANDLER]
    if not marked and CAPABILITY not in getattr(program, 'capability_dependencies', ()):
        return ()
    if ((program.event, program.active_zone) != ('characteristics.evaluate', 'battlefield')
            or len(program.handlers) != 1 or program.effects or program.target_schema is not None
            or program.cost_schema is not None):
        raise ValueError('Opponent player Protection requires the original single battlefield static ability')
    OpponentPlayerProtectionHandler().validate(marked[0] if len(marked) == 1 else {})
    return DEPENDENCIES


def opponent_protection_fragments(host, seat):
    player = host.state.players.get(seat)
    active_seats = tuple(getattr(host, 'active_seats', ()))
    if player is None or seat not in active_seats:
        return ()
    handler = OpponentPlayerProtectionHandler()
    for object_id in player.zones['battlefield']:
        source = host.state.cards[object_id]
        if source.controller != seat or source.phased_out:
            continue
        for fragment in host._effective_ability_fragments(source):
            if not isinstance(fragment, StaticComponentSpec):
                continue
            program = host.semantics.get(fragment.semantic_key)
            if program is None or not host.semantic_program_is_current_trusted(program):
                continue
            for item in program.handlers:
                if item.get('handler_id') != HANDLER:
                    continue
                handler.validate(item)
                try:
                    required = runtime_dependencies(program)
                except (TypeError, ValueError, KeyError):
                    continue
                if not set(required) <= set(program.capability_dependencies):
                    continue
                return tuple(ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.PLAYER, opponent, 4))
                             for opponent in native_opponent_protection_seats(list(active_seats), seat))
    return ()
