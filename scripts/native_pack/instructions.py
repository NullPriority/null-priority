"""Transform closed source-bound V2 effect nodes into native operands."""

from quorune.rules.declared_attacks_damage import instruction as declared_attack_damage

from .context import KEYWORDS, PackError
from .predicates import lower_object_predicate
from .tokens import lower_fixed_creature_token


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
    return _spell_source(ability) or (
        ability is not None and ability.event == "permanent.enter.self"
        and ability.active_zone == "battlefield" and ability.event_condition is None
        and "current_ability_fragment_required" in ability.coverage
    )


def _lower_damage(context, node, targets):
    if node.get("source") != "$source" or not _positive(node.get("amount")):
        return None
    if _fields(node, "op", "source", "target", "amount") and node["target"] == "$target.0" and len(targets) == 1:
        if not _targeted_damage_source(context):
            raise PackError("targeted damage requires a spell or a sealed self-entry trigger")
        return {"op": "damage", "amount": node["amount"], "target": 0}
    if (context is not None and context.current_ability is not None
            and not targets and node == declared_attack_damage()
            and type(node["declared_attacker_recipient_damage"]) is int
            and "trigger.event.qualified_attack_singular" in context.current_ability.capability_dependencies):
        return {"op": "damage_to", "amount": node["amount"], "recipient": "declared_attack"}
    return None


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


def lower(context, effect, targets):
    """Lower exactly one represented instruction, preserving producer order."""
    if not isinstance(effect, dict):
        return None
    op = effect.get("op")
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
    if op == "place_counters" and _fields(effect, "op", "card", "counter", "amount", "source"):
        if (effect["card"] == "$target.0" and effect["source"] == "$source"
                and effect["counter"] == "+1/+1" and targets == ["creature"] and _positive(effect["amount"])):
            return {"op": "add_counters", "target": 0, "count": effect["amount"], "kind": "plus_one_plus_one"}
    if op == "counter_stack_target" and _fields(effect, "op", "stack"):
        if effect["stack"] == "$target.0" and targets == [{"stack_spell": {"exclude_self": True}}]:
            if context is None or not _spell_source(context.current_ability):
                raise PackError("stack counter requires a resolving spell source")
            return {"op": "counter_stack_target", "target": 0}
    if op in ("grant_keyword_until_end_of_turn", "modify_stats_until_end_of_turn"):
        return _lower_target_modifier(effect, targets, legacy=legacy)
    if op == "modify_all_matching_permanents_until_end_of_turn":
        if not targets and _fields(effect, "op", "predicate", "power", "toughness", "keywords"):
            modifier = _modifier(effect["power"], effect["toughness"], _keywords(effect["keywords"]))
            if modifier is not None:
                return {"op": "modify_selection", "predicate": lower_object_predicate(effect["predicate"]), "modifier": modifier}
    if op == "create_token" and not targets:
        return lower_fixed_creature_token(context, effect)
    return None
