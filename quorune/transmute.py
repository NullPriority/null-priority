from __future__ import annotations

"""Printed Transmute activation and retained discarded-source information."""

import math
import re
from typing import Any, Mapping

from .abilities import ActivatedAbility
from .ability_line_normalization import strip_inline_reminder_and_granted_text
from .replacement.immutable import FrozenMap, thaw_value
from .util import mana_cost_to_vector, stable_json


TRANSMUTE_CAPABILITY = 'activation.transmute.hand'
TRANSMUTE_VALUE = '$source.discarded_mana_value'
TRANSMUTE_CONTEXT = 'transmute_discard_snapshot'
_PRINTED = re.compile(r'^Transmute\s+(?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)\.?$', re.IGNORECASE)


def fixed_transmute_ability(*, material_line: str, oracle_line: str, line_index: int) -> ActivatedAbility | None:
    match = _PRINTED.fullmatch(material_line.strip())
    if match is None:
        return None
    cost = match['cost'].upper()
    mana, complex_symbols = mana_cost_to_vector(cost)
    if complex_symbols:
        return None
    return ActivatedAbility(ability_id=f'ab{line_index + 1}', line_index=line_index,
        oracle_line=oracle_line, cost_text=cost,
        effect_text='Search your library for a card with the discarded card\'s mana value, reveal it, put it into your hand, then shuffle.',
        zones=('hand',), mana=FrozenMap(mana), discard_source=True, sorcery_speed=True)


def _transmute_selector() -> dict[str, Any]:
    return {'mana_value': {'equal': TRANSMUTE_VALUE}}


def transmute_search_effect() -> dict[str, Any]:
    return {'op': 'search', 'zone': 'library', 'selector': _transmute_selector(),
        'count': {'minimum': 1, 'maximum': 1}, 'destination': 'hand', 'reveal': True, 'shuffle_after': True}


def _matches_transmute_search(effect: object) -> bool:
    # Mapping equality alone admits True or 1.0 as the count and 1 as reveal.
    if not isinstance(effect, Mapping) or effect != transmute_search_effect():
        return False
    return (
        effect['reveal'] is True
        and effect['shuffle_after'] is True
        and all(type(effect['count'][key]) is int for key in ('minimum', 'maximum'))
    )


def _matches_transmute_price(cost: object, expected: ActivatedAbility | None = None) -> bool:
    from .compiler.activated_costs import activated_ability_cost

    if not isinstance(cost, Mapping):
        return False
    if expected is None:
        # Shape checks have only a price. Program closure also binds the
        # price to the actual printed line and its descriptor below.
        if type(cost.get('text')) is not str:
            return False
        line = 'Transmute ' + cost['text']
        expected = fixed_transmute_ability(material_line=line, oracle_line=line, line_index=0)
        if expected is None:
            return False
    return stable_json(thaw_value(cost)) == stable_json(activated_ability_cost(expected))


def transmute_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None) -> tuple[str, ...]:
    if set(mechanic_ids) != {'transmute'} or target_schema is not None or len(effects) != 1:
        return ()
    if not _matches_transmute_search(effects[0]):
        return ()
    if cost_schema is not None and not _matches_transmute_price(cost_schema):
        return ()
    return (TRANSMUTE_CAPABILITY,)


def is_closed_transmute_program(program: Any) -> bool:
    from .semantic_runtime.activated_abilities import activated_abilities_from_descriptors
    if getattr(program, 'event', None) != 'activate' or getattr(program, 'active_zone', None) != 'hand' or TRANSMUTE_CAPABILITY not in program.capability_dependencies:
        return False
    mechanics = set(program.coverage) - {'generated_oracle_ir', 'runtime_static_handler'}
    if not transmute_node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=mechanics):
        return False
    if (len(program.handlers) != 1 or not isinstance(program.handlers[0], Mapping)
            or type(program.handlers[0].get('schema_version')) is not int
            or program.handlers[0].get('requires_complete_card_program') is not True):
        return False
    try:
        abilities = activated_abilities_from_descriptors(program.handlers)
    except ValueError:
        return False
    if len(abilities) != 1:
        return False
    ability = abilities[0]
    # CR 702.53b. The catalog carries the printed ability in every zone.
    # Validate the whole descriptor, including the price, independently of
    # the source's current zone or available actions.
    expected = fixed_transmute_ability(
        material_line=strip_inline_reminder_and_granted_text(ability.oracle_line),
        oracle_line=ability.oracle_line,
        line_index=ability.line_index,
    )
    return (
        expected is not None
        and ability == expected
        and _matches_transmute_price(getattr(program, 'cost_schema', None), expected)
    )


def _valid_mana_value(value: object) -> bool:
    if type(value) not in (int, float) or value < 0:
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def capture_transmute_discard(host: Any, program: Any, source: Any) -> dict[str, Any]:
    if program is None:
        return {}
    # A declared search or a use of the reserved discard selector must
    # fail before payment if any other part of the program was changed.
    if (TRANSMUTE_CAPABILITY not in getattr(program, 'capability_dependencies', ())
            and 'transmute' not in getattr(program, 'coverage', ())
            and not any(isinstance(effect, Mapping)
                        and effect.get('selector') == _transmute_selector()
                        for effect in program.effects)):
        return {}
    if not is_closed_transmute_program(program) or source.zone != 'hand':
        raise ValueError('Transmute requires its capability and a source in hand')
    value = host._target_snapshot(source.ref).get('mana_value')
    if not _valid_mana_value(value):
        raise ValueError('Transmute source mana value is unavailable')
    return {TRANSMUTE_CONTEXT: {'schema_version': 1, 'source_object_id': source.object_id,
        'source_logical_object_id': source.logical_object_id, 'mana_value': value, 'characteristics_defined': True}}


def finalize_transmute_discard(host: Any, source: Any, context: dict[str, Any]) -> None:
    if not context:
        return
    # CR701.9c: an unrevealed discard redirected into a hidden zone has
    # undefined characteristics, even though its pre-discard value was known.
    from .zone_transition_model import PUBLIC_ZONES
    defined = source.zone in PUBLIC_ZONES and not source.face_down
    context[TRANSMUTE_CONTEXT]['characteristics_defined'] = bool(
        defined or set(host.active_seats) <= set(source.revealed_to))


def retained_transmute_mana_value(item: Any) -> int | float | None:
    snapshot = item.context.get(TRANSMUTE_CONTEXT)
    if not isinstance(snapshot, Mapping) or set(snapshot) != {
        'schema_version', 'source_object_id', 'source_logical_object_id', 'mana_value', 'characteristics_defined'}:
        raise ValueError('Transmute discard snapshot is missing or malformed')
    value = snapshot['mana_value']
    if type(snapshot['schema_version']) is not int or snapshot['schema_version'] != 1 or (
        type(snapshot['source_object_id']) is not str or not snapshot['source_object_id']
        or type(snapshot['source_logical_object_id']) is not str or not snapshot['source_logical_object_id']
        or type(snapshot['characteristics_defined']) is not bool
        or snapshot['source_object_id'] != item.source_object_id
        or snapshot['source_logical_object_id'] != item.context.get('source_logical_object_id')
        or not _valid_mana_value(value)
    ):
        raise ValueError('Transmute discard snapshot identity or mana value is invalid')
    return value if snapshot['characteristics_defined'] else None
