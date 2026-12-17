"""Targeted time travel sequences and a revalidated shared-type damage set."""
from ..replacement.immutable import thaw_value

HAND = "suspend_nonland_from_hand"
DAMAGE = "shared_creature_type_damage"
HAND_CAP = "zone.exile.optional_nonland_mana_value_suspend"
DAMAGE_CAP = "damage.batch.target_shared_creature_type"
CREATURE = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
OPPONENT = {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}
HAND_DEPS = (HAND_CAP, "zone.draw.library_to_hand", "zone.change.destination_replacement",
             "counter.placement.quantity_replacement", "casting.lifecycle.fixed_zone_cast", "target.revalidate_resolution")
DAMAGE_DEPS = (DAMAGE_CAP, "damage.amount.positive", "damage.batch.fixed_set", "damage.result.multitype_permanent",
               "damage.source.stack_current_or_lki", "state_query.permanent.shared_creature_type", "target.revalidate_resolution")


def reciprocal():
    return tuple(effect for player in ("$controller", "$target.0") for effect in (
        {"op": "draw", "player": player, "count": 2, "private": True},
        {"op": HAND, "player": player},
    ))


def restriction():
    return ({"op": "grant_declaration_restriction_until_end_of_turn", "card": "$target.0", "restriction": "cant_block"},
            {"op": "add_subtype_until_end_of_turn", "card": "$target.0", "subtype": "Coward"})


def damage():
    return {"op": "damage_fixed_set", "source": "$source", "amount": 3, DAMAGE: "$target.0"}


def targeted_dependencies(effects, schema, mechanics):
    from .time_travel import DEPENDENCIES
    from .node_capability_shapes import temporary_declaration_restriction_node_capabilities
    rows = tuple(thaw_value(e) for e in effects)
    schema = thaw_value(schema)
    if not schema or type(schema.get("count")) is not int or "cr-115-targets" not in mechanics:
        return ()
    if ("shared-creature-type-damage" in mechanics and schema == CREATURE and rows == (damage(),)
            and type(rows[0]["amount"]) is int):
        return DAMAGE_DEPS
    suffix = ()
    if rows and rows[-1] == {"op": "time_travel"}:
        if "time-travel" not in mechanics:
            return ()
        suffix, rows = DEPENDENCIES, rows[:-1]
    if ("reciprocal-hand-suspend" in mechanics and schema == OPPONENT and rows == reciprocal()
            and all(type(row["count"]) is int and row["private"] is True for row in rows[::2])):
        return (*HAND_DEPS, *suffix)
    if "temporary-block-subtype" in mechanics and schema == CREATURE and rows == restriction():
        deps = temporary_declaration_restriction_node_capabilities(
            effects=rows[:1], target_schema=schema, mechanic_ids=mechanics)
        if deps:
            return (*deps, "continuous.resolution.fixed_characteristics_until_end_of_turn", *suffix)
    return ()


def bind_damage(host, value, item):
    from ..announced_damage import ANNOUNCED_DAMAGE_EFFECT_FIELD, AllocatedDamageRecipient
    from ..shared_creature_type_model import canonical_creature_types
    if (value != damage() or type(value["amount"]) is not int or item.context.get("targets_revalidated") is not True
            or len(item.targets) != 1 or not item.targets[0]):
        raise ValueError("Shared-type damage needs one revalidated creature")
    target = host._resolve_object(item.controller, item.targets[0], zones={"battlefield"})
    def creature_types(card):
        types, subtypes, _ = host._type_parts(host._effective_card_data(card)["type_line"])
        return set(canonical_creature_types(subtypes)) if "creature" in types else None
    kinds = creature_types(target)
    if kinds is None or target.phased_out:
        raise ValueError("Shared-type damage target is no longer a creature")
    from ..native_rules import native
    cards, rows = [target], [sorted(kinds)]
    for card in sorted(host.state.cards.values(), key=lambda c: c.ref):
        if card.zone == "battlefield" and not card.phased_out and card.object_id != target.object_id:
            other = creature_types(card)
            if other is not None:
                cards.append(card)
                rows.append(sorted(other))
    recipients = [cards[index] for index in native.shared_type_recipients(rows)]
    return {"op": "damage_fixed_set", "source": "$source", "amount": 3 * len(recipients),
            ANNOUNCED_DAMAGE_EFFECT_FIELD: [
                AllocatedDamageRecipient(card.ref, card.logical_object_id, 3).to_dict() for card in recipients
            ]}


def suspend_selected(host, card, intent, types, selections):
    from ..errors import GameRuleError
    from ..public_quantity_reductions import public_mana_value
    from ..counter_placement import CounterPlacementRequest, prepare_counter_placements, commit_prepared_counter_placements
    from ..suspend import record_cast_suspension
    if card.owner != intent.actor or "land" in types or card.object_kind != "card":
        raise GameRuleError("Choose an owned nonland card")
    host.move_card(card.object_id, "exile", reason=intent.reason, semantic_events=True,
                   replacement_selections=selections)
    if card.zone != "exile":
        return ""
    amount = public_mana_value(host._effective_card_data(card))
    if amount:
        request = CounterPlacementRequest(subject_kind="permanent", subject_id=card.object_id,
            counter_name="time", amount=amount, placing_player=intent.actor, source_ref=intent.suspend_source,
            effect_generated=True)
        prepared = prepare_counter_placements(host, (request,))
        commit_prepared_counter_placements(host, prepared, reason=intent.reason)
    record_cast_suspension(host, card)
    return card.ref
