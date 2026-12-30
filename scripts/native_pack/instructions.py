"""Transform closed source-bound V2 effect nodes into native operands."""

from quorune.rules.declared_attacks_damage import instruction as declared_attack_damage

from .context import KEYWORDS, PackError
from .predicates import lower_object_predicate
from .quantities import lower_amount
from .tokens import lower_creature_token


def _fields(node, *names):
    return set(node) == set(names)


def _signed(value):
    return type(value) is int and -(2**31) <= value < 2**31


def _positive(value):
    return _signed(value) and value > 0


def _keywords(names):
    if not isinstance(names, list) or any(type(name) is not str for name in names):
        return None
    values = [KEYWORDS.get(name.casefold()) for name in names]
    if None in values or len(set(values)) != len(values):
        return None
    return values


def _modifier(power, toughness, keywords):
    if _signed(power) and _signed(toughness) and keywords is not None and (power or toughness or keywords):
        return {"power": power, "toughness": toughness, "keywords": keywords}
    return None


def _spell_source(ability):
    return ability is not None and ability.event == "resolve" and ability.active_zone == "stack"


def _targeted_damage_source(context):
    if context is None or context.schema_version == 1:
        # The frozen V1 caller separately restricts triggered bodies to draw.
        return True
    ability = context.current_ability
    if (context.schema_version >= 3 and ability is not None
            and ability.event == "activate" and ability.active_zone == "battlefield"):
        costs = ability.cost_schema or {}
        mana = costs.get("mana")
        if (context.schema_version >= 5 and "activation.selected_zone_change.fixed" in ability.capability_dependencies
                and type(costs.get("choices")) is list and len(costs["choices"]) == 1):
            return True
        return (isinstance(mana, dict) and all(type(value) is int and value == 0 for value in mana.values())
                and (costs.get("tap_source") is True or costs.get("sacrifice_source") is True))
    if (context.schema_version >= 5 and ability is not None
            and (ability.event, ability.active_zone) == ("creature.dies.self", "battlefield")
            and "damage.source.stack_current_or_lki" in ability.capability_dependencies):
        return True
    return _spell_source(ability) or (
        ability is not None and ability.event == "permanent.enter.self"
        and ability.active_zone == "battlefield" and ability.event_condition is None
        and "current_ability_fragment_required" in ability.coverage
    )


def _lower_damage(context, node, targets):
    if node.get("source") != "$source":
        return None
    if _fields(node, "op", "source", "target", "amount") and node["target"] == "$target.0" and len(targets) == 1:
        if not _targeted_damage_source(context):
            raise PackError("targeted damage requires a spell or a sealed self-entry trigger")
        amount = node["amount"]
        if _positive(amount):
            return {"op": "damage", "amount": amount, "target": 0}
        if (context is not None and context.schema_version >= 3
                and _spell_source(context.current_ability) and isinstance(amount, dict)
                and amount.get("origin") == "paid_sacrifice_creature_stat"):
            from .costs import lower_spell

            paid = lower_spell(context, context.current_ability)
            objects = paid.get("objects", []) if paid else []
            if len(objects) != 1 or objects[0].get("kind") != "sacrifice":
                raise PackError("paid damage requires its one declared creature sacrifice")
            return {"op": "damage_amount", "amount": lower_amount(amount, paid_slot=0), "target": 0}
    if (_fields(node, "op", "source", "target", "amount") and node["target"] == "$controller"
            and context is not None and context.schema_version >= 4 and not targets):
        from .tap_subscriptions import lower as lower_tap_subscription

        ability = context.current_ability
        if (ability is None or ability.event != "permanent.tap" or ability.target_schema is not None
                or lower_tap_subscription(context, ability) is None
                or not {"damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki"}
                       <= set(ability.capability_dependencies)
                or not _positive(node["amount"])):
            raise PackError("controller damage needs the exact committed self-tap subscription")
        return {"op": "damage_to", "amount": node["amount"], "recipient": "controller"}
    declared_version = node.get("declared_attacker_recipient_damage")
    if (context is not None and context.current_ability is not None and not targets
            and type(declared_version) is int
            and declared_version in ((1, 2, 3) if context.schema_version >= 3 else (1,))
            and node == declared_attack_damage(declared_version)
            and _positive(node.get("amount"))
            and type(node["declared_attacker_recipient_damage"]) is int
            and "trigger.event.qualified_attack_singular" in context.current_ability.capability_dependencies):
        return {"op": "damage_to", "amount": node["amount"], "recipient": "declared_attack"}
    return None


def _target_predicate(targets, kind):
    if len(targets) != 1 or not isinstance(targets[0], dict):
        return None
    body = targets[0].get(kind)
    return body.get("predicate") if isinstance(body, dict) else None


def _creature_target(targets):
    predicate = _target_predicate(targets, "object")
    return targets == ["creature"] or (isinstance(predicate, dict)
        and predicate.get("zones") == ["battlefield"]
        and ("creature" in predicate.get("types_all", ()) or predicate.get("types_any") == ["creature"]))


def _lower_target_modifier(node, targets, *, legacy):
    if len(targets) != 1 or node.get("card") != "$target.0":
        return None
    op = node["op"]
    if op == "grant_keyword_until_end_of_turn" and _fields(node, "op", "card", "keyword"):
        modifier = _modifier(0, 0, _keywords([node["keyword"]]))
        if modifier is not None:
            return {"op": "modify_target", "target": 0, "modifier": modifier}
    if op != "modify_stats_until_end_of_turn":
        return None
    modifier = _modifier(node.get("power"), node.get("toughness"), [])
    if modifier is None:
        return None
    if _fields(node, "op", "card", "power", "toughness"):
        if legacy and targets == ["creature"]:
            return {"op": "targeted_temporary_modifier", "target": 0, **modifier}
        return {"op": "modify_target", "target": 0, "modifier": modifier}
    if not _fields(node, "op", "card", "power", "toughness", "target_condition"):
        return None
    condition = node["target_condition"]
    if (not isinstance(condition, dict) or not _fields(condition, "has_any_counter", "queries_any")
            or condition["has_any_counter"] is not False
            or not isinstance(condition["queries_any"], list) or len(condition["queries_any"]) != 1):
        return None
    # False disables the separate any-counter disjunct in the source descriptor.
    predicate = lower_object_predicate(condition["queries_any"][0])
    return {"op": "modify_target", "target": 0, "modifier": modifier, "condition": predicate}


def _lower_source_modifier(context, node, targets):
    unset = ("base_power", "base_toughness", "set_card_types", "set_subtypes", "set_colors")
    ability = context.current_ability
    if (targets or ability is None or ability.active_zone != "battlefield" or ability.event == "resolve"
            or not _fields(node, "op", "card", "power", "toughness", "keywords", *unset)
            or node["card"] != "$source.zone_object" or any(node[field] is not None for field in unset)
            or "continuous.resolution.fixed_source_characteristics_until_end_of_turn" not in ability.capability_dependencies
            or "continuous.resolution.fixed_characteristics_until_end_of_turn" not in ability.capability_dependencies):
        return None
    modifier = _modifier(node["power"], node["toughness"], _keywords(node["keywords"]))
    if modifier is not None:
        return {"op": "modify_source", "modifier": modifier}
    return None


def _lower_soulbond_choice(context, node, targets):
    from quorune.soulbond_model import SOULBOND_CAPABILITY, SOULBOND_CHOICE_OPERATION

    ability = context.current_ability
    if (targets or ability is None or ability.active_zone != "battlefield"
            or SOULBOND_CAPABILITY not in ability.capability_dependencies
            or ability.event not in ("permanent.enter.self", "permanent.enter")):
        return None
    other = ability.event == "permanent.enter"
    expected = {
        "op": SOULBOND_CHOICE_OPERATION,
        "player": "$controller",
        "source_ref": "$source",
        "source_identity": "$context.source_logical_object_id",
        "mode": "other_entry" if other else "source_entry",
        "entered_ref": "$context.card" if other else None,
        "entered_identity": "$context.card_object_identity" if other else None,
    }
    if node == expected:
        return {"op": "soulbond_choice"}
    return None


def lower(context, effect, targets):
    """Lower exactly one represented instruction, preserving producer order."""
    if not isinstance(effect, dict):
        return None
    op = effect.get("op")
    if context is not None and context.schema_version >= 6:
        if op == "offer_soulbond_pair":
            return _lower_soulbond_choice(context, effect, targets)
        from .allocated_damage import lower as lower_allocated_damage
        from .living_weapon import lower as lower_living_weapon
        from .public_zone import lower as lower_public_zone

        for lowered in (lower_allocated_damage(context, effect),
                        lower_living_weapon(context, effect, targets),
                        lower_public_zone(context, effect, targets)):
            if lowered is not None:
                return lowered
    if context is not None and context.schema_version >= 5:
        from .private_sequence import lower as lower_private_sequence
        from .target_followon import lower as lower_target_followon

        for lower_body in (lower_target_followon, lower_private_sequence):
            result = lower_body(context, effect, targets)
            if result is not None:
                return result
    if context is not None and context.schema_version >= 4:
        from .library import lower as lower_library
        from .ordered import lower as lower_ordered

        for lower_body in (lower_library, lower_ordered):
            ordered = lower_body(context, effect, targets)
            if ordered is not None:
                return ordered
    if context is not None and context.schema_version >= 3:
        from .recipients import lower as lower_recipient

        scoped = lower_recipient(context, effect, targets)
        if scoped is not None:
            return scoped
    legacy = context is None or context.schema_version == 1
    bounded_targets = not targets if legacy else len(targets) <= 1
    if op == "damage":
        return _lower_damage(context, effect, targets)
    if op == "draw" and _fields(effect, "op", "player", "count", "private"):
        if effect["player"] == "$controller" and effect["private"] is True and bounded_targets and _positive(effect["count"]):
            return {"op": "draw", "amount": effect["count"]}
    if op == "life" and _fields(effect, "op", "player", "delta"):
        if effect["player"] == "$controller" and bounded_targets and _positive(effect["delta"]):
            return {"op": "gain_life", "amount": effect["delta"]}
    if op in ("bounce", "destroy", "exile") and _fields(effect, "op", "card"):
        if effect["card"] == "$target.0" and targets == ["creature"]:
            return {"op": "return_to_hand" if op == "bounce" else op, "target": 0}
        if (op == "bounce" and context is not None and context.schema_version >= 4
                and len(targets) == 1 and isinstance(targets[0], dict)
                and targets[0].get("object", {}).get("predicate", {}).get("zones") == ["battlefield"]
                and effect["card"] == "$target.0"):
            return {"op": "return_to_hand", "target": 0}
    if (op == "exile_public_graveyard_card" and context is not None and context.schema_version >= 4
            and _spell_source(context.current_ability)
            and _fields(effect, "op", "card") and effect["card"] == "$target.0"):
        predicate = _target_predicate(targets, "object")
        if isinstance(predicate, dict) and predicate.get("zones") == ["graveyard"]:
            return {"op": "exile", "target": 0}
    if (context is not None and context.schema_version >= 3 and op == "return_graveyard_card_to_owner_hand"
            and _fields(effect, "op", "card") and effect["card"] == "$target.0"
            and _target_predicate(targets, "own_graveyard") is not None):
        return {"op": "return_to_hand", "target": 0}
    if op == "place_counters" and _fields(effect, "op", "card", "counter", "amount", "source"):
        if (context is not None and context.schema_version >= 5 and not targets
                and effect["card"] == "$source.zone_object" and effect["source"] == "$source"
                and effect["counter"] == "page" and type(effect["amount"]) is int and effect["amount"] == 1
                and "trigger.event.owned_commander_entry_or_attack" in context.current_ability.capability_dependencies):
            return {"op": "add_source_counters", "count": 1, "kind": "page"}
        if (effect["card"] == "$target.0" and effect["source"] == "$source"
                and effect["counter"] == "+1/+1" and _creature_target(targets) and _positive(effect["amount"])):
            return {"op": "add_counters", "target": 0, "count": effect["amount"], "kind": "plus_one_plus_one"}
        if (context is not None and context.schema_version >= 3 and not targets
                and context.current_ability.event == "creature.attacks"
                and effect["card"] == "$source.zone_object" and effect["source"] == "$source"
                and effect["counter"] == "+1/+1" and _positive(effect["amount"])):
            return {"op": "add_source_counters", "count": effect["amount"], "kind": "plus_one_plus_one"}
    if op == "counter_stack_target" and _fields(effect, "op", "stack"):
        stack = targets[0].get("stack_spell") if len(targets) == 1 and isinstance(targets[0], dict) else None
        if (effect["stack"] == "$target.0" and isinstance(stack, dict) and stack.get("exclude_self") is True
                and (set(stack) == {"exclude_self"} or context is not None and context.schema_version >= 5)) :
            if context is None or not _spell_source(context.current_ability):
                raise PackError("stack counter requires a resolving spell source")
            return {"op": "counter_stack_target", "target": 0}
    if op in ("grant_keyword_until_end_of_turn", "modify_stats_until_end_of_turn"):
        return _lower_target_modifier(effect, targets, legacy=legacy)
    if op == "apply_source_characteristics_until_end_of_turn" and context is not None and context.schema_version >= 3:
        return _lower_source_modifier(context, effect, targets)
    if op == "modify_all_matching_permanents_until_end_of_turn":
        if not targets and _fields(effect, "op", "predicate", "power", "toughness", "keywords"):
            modifier = _modifier(effect["power"], effect["toughness"], _keywords(effect["keywords"]))
            if modifier is not None:
                return {"op": "modify_selection", "predicate": lower_object_predicate(effect["predicate"]), "modifier": modifier}
    if op == "create_token" and not targets:
        return lower_creature_token(context, effect)
    return None
