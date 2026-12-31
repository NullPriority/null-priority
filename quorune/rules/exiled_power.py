from dataclasses import dataclass
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent
from .committed_quantity_followups import CommittedQuantityFollowup

TEXT = ('Exile all creatures. Each player creates a 0/0 green and blue Fractal creature token and puts a '
        'number of +1/+1 counters on it equal to the total power of creatures they controlled that were exiled this way.')
OP = 'exile_creatures_then_power_tokens'
CAP = 'token.creation.exiled_power_by_controller'
DEPS = (CAP, 'permanent.exile.effect', 'token.creation.fixed_distributed', 'token.creation.post_creation_counter')


def validate(effect, actor='$controller', source='$source'):
    from ..created_token_counter_model import validate_single_created_token
    from ..compiler.token_templates import fixed_token_creation_effect_template
    template = fixed_token_creation_effect_template('Create a 0/0 green and blue Fractal creature token.')
    if (template is None or type(effect.get('schema_version')) is not int or FrozenMap(effect) != FrozenMap({
            'op': OP, 'schema_version': 1, 'controller': actor, 'source': source,
            'token': {**template.effect, 'controller': actor}, 'token_mechanics': list(template.mechanics)})):
        raise ValueError('Malformed exile and power token instruction')
    return (*DEPS, *validate_single_created_token(effect))


@dataclass(frozen=True, slots=True)
class PowerExile(MoveObjectsSimultaneouslyIntent):
    definition: FrozenMap | None = None


def followup(seats, token, frozen=(), moved=()):
    from ..native_rules import native
    exiled_power_by_controller = native.exiled_power_by_controller
    committed = [card.object_id for card in moved if card.zone == 'exile'
                 and card.logical_object_id != frozen[card.object_id][0]]
    totals = exiled_power_by_controller(list(seats),
        [(key, controller, power) for key, (_, controller, power) in dict(frozen).items()], committed)
    return CommittedQuantityFollowup((FrozenMap({'op': 'create_distributed_tokens',
        'controller': '$controller', 'token': token, 'committed_exiled_power': dict(totals)}),))
