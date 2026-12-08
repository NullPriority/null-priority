from __future__ import annotations

"""Use original cast facts for a legendary prefix without Cascade's extra face limit."""

from ..errors import GameRuleError
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


CAPABILITY = "casting.resolution.legendary_hand_cast_revealed_prefix"
OPERATION = "legendary_hand_cast_revealed_prefix"
TEMPLATE = "legendary-from-hand-committed-cast-exiled-prefix-v1"
PRODUCER = "legendary_hand_cast_prefix"
RECEIPT = "legendary_hand_cast_exile_scan_receipt"
DEPENDENCIES = (CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "trigger.keyword.cascade")


def condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "from", "op": "eq", "value": "hand"},
        {"field": "supertypes", "op": "contains_any", "value": ["legendary"]},
    ]}


def effect():
    return {"op": OPERATION, "schema_version": 1}


def legendary_hand_reveal_dependencies(program, *, allow_provisional=False):
    if (CAPABILITY not in program.capability_dependencies
            and not any(row.get("op") == OPERATION for row in nested_effects(program.effects))):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or len(program.effects) != 1
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None
            or program.requires_arbiter and not (allow_provisional and program.trust_level == 'provisional')
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or type(program.effects[0].get("schema_version")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("A legendary prefix requires the exact original controlled hand cast")
    return DEPENDENCIES


def supports_legendary_hand_reveal_operation(program, operation):
    if operation != OPERATION:
        return False
    try:
        return bool(legendary_hand_reveal_dependencies(program, allow_provisional=True))
    except (TypeError, ValueError, KeyError):
        return False


def _original_cast(host, item):
    from .spell_cast_events import SpellCastEvent

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or CAPABILITY not in program.capability_dependencies or not legendary_hand_reveal_dependencies(program)
            or not host.semantic_program_is_current_trusted(program) or item.targets
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.context.get("event") != "spell.cast"):
        raise GameRuleError("The revealed prefix lost its original resolving legendary hand-cast trigger")
    cast = SpellCastEvent.from_context(item.context.get("event_context"))
    if (cast.origin != "hand" or "legendary" not in cast.supertypes or cast.mana_value is None
            or cast.stack_ref != item.context.get("stack")
            or cast.logical_object_id != item.context.get("logical_object_id")
            or item.kind == "triggered_ability" and cast.controller != item.controller):
        raise GameRuleError("The revealed prefix changed the original legendary spell and its committed mana value")
    return cast


def _identity(card):
    return (card.object_id, card.logical_object_id, card.ref, card.owner)


def _candidate(host, card, upper):
    from ..public_quantity_reductions import public_mana_value

    data = host._effective_card_data(card)
    types, _, supertypes = host._type_parts(data["type_line"])
    return native.original_legendary_reveal_candidate(tuple(types), tuple(supertypes), public_mana_value(data), upper)


def require_legendary_exile_choice(host, item, candidate, cleanup):
    initial = _original_cast(host, item)
    known = {"schema_version": 1, "stack": item.ref, "cast_stack": initial.stack_ref,
             "candidate": _identity(candidate), "cleanup": tuple(_identity(card) for card in cleanup)}
    if (FrozenMap(item.context.get(RECEIPT, {})) != FrozenMap(known) or candidate.owner != item.controller
            or candidate.zone != "exile" or candidate.face_down or not _candidate(host, candidate, initial.mana_value)
            or any(card.owner != candidate.owner or card.object_id == candidate.object_id or card.zone != "exile"
                   for card in cleanup) or len({card.object_id for card in cleanup}) != len(cleanup)):
        raise GameRuleError("The exiled candidate and remainder lost their original authorized prefix")


def begin_legendary_hand_reveal(host, item):
    initial = _original_cast(host, item)
    if RECEIPT in item.context:
        raise GameRuleError("The original legendary prefix can resolve only once")
    actor = item.controller
    cleanup = []
    candidate = None
    if actor in host.active_seats:
        library = host.state.players[actor].zones["library"]
        while library:
            card = host.state.cards[library[-1]]
            if not card.is_card_object or card.owner != actor:
                raise GameRuleError("The revealed prefix needs an owned physical library card")
            host.move_card(card.object_id, "exile", reason="Legendary cast revealed prefix",
                           reveal_to=host.seats, semantic_events=True)
            if card.zone == "library":
                break
            if card.zone != "exile":
                continue
            if _candidate(host, card, initial.mana_value):
                candidate = card
                break
            cleanup.append(card)
    if candidate is not None and host._one_shot_exile_cast_options(actor=actor, card=candidate, maximum_mana_value=None):
        item.context[RECEIPT] = {"schema_version": 1, "stack": item.ref, "cast_stack": initial.stack_ref,
                                 "candidate": _identity(candidate), "cleanup": tuple(_identity(card) for card in cleanup)}
        host._begin_one_shot_exile_cast_choice(item=item, card=candidate, cleanup_cards=cleanup, maximum_mana_value=None, producer=PRODUCER)
        return
    host._finish_one_shot_exile_cast_resolution(item=item, producer=PRODUCER, cleanup_cards=cleanup,
        candidate_ref=candidate.ref if candidate is not None else None,
        outcome="cast_unavailable" if candidate is not None else "no_candidate")
