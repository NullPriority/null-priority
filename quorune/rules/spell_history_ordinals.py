"""Read an exact cast occurrence's ordinal without later casts changing it."""

from ..public_history_query_model import matching_public_history_events
from ..spell_history_ordinal_model import ColorQualifiedSpellOrdinalSpec, decode_qualified_spell_ordinal


class PublicCastColorHistoryUnavailable(ValueError):
    """The captured predicate lacks a complete public color history."""


def qualified_spell_cast_number(state,condition,context):
    spec = decode_qualified_spell_ordinal(condition)
    if isinstance(spec, ColorQualifiedSpellOrdinalSpec):
        try:
            return color_qualified_spell_cast_ordinal(state, context)
        except PublicCastColorHistoryUnavailable:
            # A markerless record does not establish a matching v2 occurrence.
            return None
    return qualified_spell_cast_ordinal(state, spec.query, context)


def qualified_spell_cast_ordinal(state, query, context):
    caster=context.get('controller');identity=context.get('logical_object_id');types=context.get('types')
    if type(caster) is not str or caster not in state.players or type(identity) is not str or not identity:
        raise ValueError('A spell ordinal requires its exact committed caster and incarnation')
    if not isinstance(types,(list,tuple)) or any(type(value) is not str for value in types):raise ValueError('A spell ordinal requires sealed card types')
    history=state.turn_history
    matches=matching_public_history_events(state,caster,query)
    if matches is None:raise ValueError('Qualified spell history is unavailable')
    occurrences=[event for event in history.events if event.kind=='spell_cast' and event.actor==caster and event.object_incarnation==identity]
    if len(occurrences)!=1 or tuple(sorted(set(types)))!=occurrences[0].types:
        raise ValueError('Spell ordinal occurrence is absent, ambiguous or disagrees with sealed history')
    for number,event in enumerate(matches,1):
        if event.object_incarnation==identity:return number
    return 0


def _sealed_colors(values):
    if (not isinstance(values, (list, tuple))
            or any(type(value) is not str or value not in {"W", "U", "B", "R", "G"} for value in values)
            or len(values) != len(set(values))):
        raise ValueError("Color-qualified spell ordinal requires sealed cast colors")
    return tuple(color for color in "WUBRG" if color in values)


def color_qualified_spell_cast_ordinal(state, context):
    caster = context.get("controller")
    identity = context.get("logical_object_id")
    types = context.get("types")
    if (type(caster) is not str or caster not in state.players or type(identity) is not str or not identity
            or ("player" in context and context["player"] != caster)
            or not isinstance(types, (list, tuple)) or any(type(value) is not str for value in types)):
        raise ValueError("Color-qualified cast ordinal requires its authenticated caster and occurrence")
    colors = _sealed_colors(context.get("colors"))
    history = state.turn_history
    if (history is None or history.schema_version != 1 or history.turn_sequence != state.turn_sequence
            or type(history.spell_color_history_version) is not int or history.spell_color_history_version != 1):
        raise PublicCastColorHistoryUnavailable("Committed current-turn spell color history is unavailable")
    occurrences = tuple(event for event in history.events if event.kind == "spell_cast")
    with_identity = tuple(event for event in occurrences if event.object_incarnation == identity)
    if (len(with_identity) != 1 or with_identity[0].actor != caster or with_identity[0].spell_colors != colors
            or with_identity[0].types != tuple(sorted(set(types)))):
        raise ValueError("Color-qualified spell occurrence disagrees with sealed history")
    ordinal = 0
    for event in occurrences:
        if event.actor != caster:
            continue
        if event.spell_colors is None:
            raise PublicCastColorHistoryUnavailable("A preceding cast lacks authenticated public color history")
        qualifies = len(event.spell_colors) >= 2
        ordinal += int(qualifies)
        if event.object_incarnation == identity:
            return ordinal if qualifies else 0
    raise ValueError("Color-qualified spell occurrence is absent")
