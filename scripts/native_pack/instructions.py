"""Transform closed source-bound V2 effect nodes into native operands."""

from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.declared_attacks_damage import instruction as declared_attack_damage

from .context import KEYWORDS, PackError
from .predicates import lower_object_predicate
from .quantities import lower_amount
from .targets import is_creature_target_list, is_permanent_target_list
from .tokens import lower_creature_token, lower_fixed_token

COUNTER_KINDS = {
    "+1/+1": "plus_one_plus_one",
    "-1/-1": "minus_one_minus_one",
    "page": "page",
    "shield": "shield",
    "stun": "stun",
    "loyalty": "loyalty",
    "lore": "lore",
    "charge": "charge",
    "fate": "fate",
    "oil": "oil",
    "time": "time",
    "finality": "finality",
    "quest": "quest",
    "age": "age",
    "verse": "verse",
    "storage": "storage",
    "ice": "ice",
    "blaze": "blaze",
    "spore": "spore",
    "level": "level",
    "defense": "defense",
}
COUNTER_KEYWORDS = {
    "flying": "flying",
    "first strike": "first_strike",
    "double strike": "double_strike",
    "deathtouch": "deathtouch",
    "haste": "haste",
    "hexproof": "hexproof",
    "indestructible": "indestructible",
    "lifelink": "lifelink",
    "menace": "menace",
    "reach": "reach",
    "trample": "trample",
    "vigilance": "vigilance",
}
_SOURCE_COUNTER_EVENTS = {
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("creature.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("land.enter", "battlefield"),
    ("creature.dies", "battlefield"),
    ("creature.dies.self", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("step.begin", "battlefield"),
    ("spell.cast", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
}
_TARGET_COUNTER_EVENTS = _SOURCE_COUNTER_EVENTS | {("resolve", "stack")}


def lower_counter_kind(name, *, schema_version=3):
    """Map a canonical counter name to the Rust ``CounterKind`` wire shape."""
    if type(name) is not str or not name.strip():
        return None
    normalized = " ".join(name.casefold().split())
    if (named := COUNTER_KINDS.get(normalized)) is not None:
        if named == "page" and schema_version < 5:
            return None
        if named == "shield" and schema_version < 6:
            return None
        return named
    if (keyword := COUNTER_KEYWORDS.get(normalized)) is not None and schema_version >= 6:
        return {"keyword": keyword}
    return None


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


_creature_target = is_creature_target_list


def _lower_target_modifier(context, node, targets, *, legacy):
    card = node.get("card")
    op = node["op"]
    if (context is not None and context.schema_version >= 6 and card == "$source.zone_object" and not targets
            and context.current_ability is not None
            and context.current_ability.active_zone == "battlefield"
            and context.current_ability.event != "resolve"):
        if op == "grant_keyword_until_end_of_turn" and _fields(node, "op", "card", "keyword"):
            modifier = _modifier(0, 0, _keywords([node["keyword"]]))
            if modifier is not None:
                return {"op": "modify_source", "modifier": modifier}
        if op == "modify_stats_until_end_of_turn" and _fields(node, "op", "card", "power", "toughness"):
            modifier = _modifier(node.get("power"), node.get("toughness"), [])
            if modifier is not None:
                return {"op": "modify_source", "modifier": modifier}
        return None
    if len(targets) != 1 or card != "$target.0":
        return None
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


def _source_modifier_follows_human_return(context, ability, node):
    return (context.schema_version >= 6 and context.current_instruction_index == 1
            and ability.event == "activate" and ability.active_zone == "battlefield"
            and ability.provenance.get("template_id") == "fixed-effect-clause-sequence-v1"
            and "permanent.return.owner_hand" in ability.capability_dependencies
            and "resolution.effect_sequence.fixed_clauses" in ability.capability_dependencies
            and ability.target_schema == {"categories": ["permanent"], "controller_relation": "you",
                                          "count": 1, "subtypes_any": ["human"], "zones": ["battlefield"]}
            and tuple(ability.effects) == ({"op": "bounce", "card": "$target.0"}, node)
            and node["power"] == 0 and node["toughness"] == 0 and node["keywords"] == ["Indestructible"])


def _lower_source_modifier(context, node, targets):
    unset = ("base_power", "base_toughness", "set_card_types", "set_subtypes", "set_colors")
    ability = context.current_ability
    if ability is None or ability.active_zone != "battlefield" or ability.event == "resolve":
        return None
    actual = set(node)
    if context.schema_version >= 6:
        required = {"op", "card", "power", "toughness"}
        valid_fields = required <= actual <= required | {"keywords", *unset}
        valid_caps = bool(
            {"continuous.resolution.fixed_source_characteristics_until_end_of_turn",
             "continuous.resolution.fixed_characteristics_until_end_of_turn"}
            & set(ability.capability_dependencies)
        )
    else:
        required = {"op", "card", "power", "toughness", "keywords"}
        valid_fields = actual == required | set(unset)
        valid_caps = {
            "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
        } <= set(ability.capability_dependencies)
    if (not valid_fields or not valid_caps or node["card"] != "$source.zone_object"
            or any(node.get(field) is not None for field in unset)):
        return None
    if targets and not _source_modifier_follows_human_return(context, ability, node):
        return None
    raw_keywords = node.get("keywords", []) if context.schema_version >= 6 else node["keywords"]
    modifier = _modifier(node["power"], node["toughness"], _keywords(raw_keywords))
    if modifier is not None:
        return {"op": "modify_source", "modifier": modifier}
    return None


def lower_place_counters(context, effect, targets):
    """Lower place_counters for any recognized Rust CounterKind (preserving V1-V5 shapes)."""
    if not _fields(effect, "op", "card", "counter", "amount", "source"):
        return None
    ability = context.current_ability if context is not None else None
    if (context is not None and context.schema_version >= 5 and ability is not None and not targets
            and effect["card"] == "$source.zone_object" and effect["source"] == "$source"
            and effect["counter"] == "page" and type(effect["amount"]) is int and effect["amount"] == 1
            and "trigger.event.owned_commander_entry_or_attack" in ability.capability_dependencies):
        return {"op": "add_source_counters", "count": 1, "kind": "page"}
    if (effect["card"] == "$target.0" and effect["source"] == "$source"
            and effect["counter"] == "+1/+1" and is_creature_target_list(targets) and _positive(effect["amount"])):
        return {"op": "add_counters", "target": 0, "count": effect["amount"], "kind": "plus_one_plus_one"}
    if (context is not None and context.schema_version >= 3 and ability is not None and not targets
            and ability.event == "creature.attacks"
            and effect["card"] == "$source.zone_object" and effect["source"] == "$source"
            and effect["counter"] == "+1/+1" and _positive(effect["amount"])):
        return {"op": "add_source_counters", "count": effect["amount"], "kind": "plus_one_plus_one"}
    if context is None or context.schema_version < 6 or ability is None or effect["source"] != "$source":
        return None
    kind = lower_counter_kind(effect["counter"], schema_version=context.schema_version)
    if kind is None or not _positive(effect["amount"]):
        return None
    source = (ability.event, ability.active_zone)
    if effect["card"] == "$source.zone_object" and not targets and source in _SOURCE_COUNTER_EVENTS:
        return {"op": "add_source_counters", "count": effect["amount"], "kind": kind}
    if effect["card"] == "$target.0" and is_permanent_target_list(targets) and source in _TARGET_COUNTER_EVENTS:
        return {"op": "add_counters", "target": 0, "count": effect["amount"], "kind": kind}
    return None


def lower_remove_all_counters(context, effect, targets):
    """Lower remove_all_counters onto Rust Operation::RemoveAllCounters or fail closed.

    Named counter sweeps (e.g. Oblivion Stone's ``counter: "fate"``) fail closed
    until ``Operation::RemoveAllCounters`` carries an optional counter filter so
    the named filter is never silently dropped.
    """
    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "remove_all_counters"):
        return None
    ability = context.current_ability
    if ability is None:
        raise PackError("remove_all_counters lacks its checked source ability")
    if "counter.removal.all_effect" not in ability.capability_dependencies:
        raise PackError("remove_all_counters lacks counter.removal.all_effect capability")
    if effect.get("source") != "$source":
        raise PackError("remove_all_counters requires $source binding")
    if "all_permanents_named_version" in effect:
        if (set(effect) != {"op", "source", "all_permanents_named_version", "counter"}
                or type(effect["all_permanents_named_version"]) is not int
                or effect["all_permanents_named_version"] != 1
                or targets):
            raise PackError("named remove_all_counters sweep has malformed fields or extra targets")
        kind = lower_counter_kind(effect["counter"], schema_version=context.schema_version)
        if kind is None:
            raise PackError(f"named remove_all_counters sweep uses unrecognized counter {effect['counter']!r}")
        predicate = lower_object_predicate(
            ObjectQuerySpec(zones=("battlefield",)).to_dict(),
            zones=["battlefield"],
            schema_version=context.schema_version,
        )
        return {"op": "remove_all_counters", "predicate": predicate, "counter": kind}
    if (set(effect) == {"op", "source", "all_permanents_then_token_exile_version"}
            and type(effect["all_permanents_then_token_exile_version"]) is int
            and effect["all_permanents_then_token_exile_version"] == 1 and not targets):
        raise PackError(
            "remove_all_counters with token exile requires a dedicated sequence lowering in rules-runtime"
        )
    if set(effect) == {"op", "source", "predicate"} and not targets:
        predicate = lower_object_predicate(effect["predicate"], zones=["battlefield"],
                                           schema_version=context.schema_version)
        return {"op": "remove_all_counters", "predicate": predicate}
    raise PackError("remove_all_counters lacks an admitted battlefield predicate shape")


def lower_draw_each_player(context, effect, targets):
    """Lower draw_each_player for all seats or Loran ab3 (controller + opponent_player)."""
    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "draw_each_player"):
        return None
    ability = context.current_ability
    if ability is None:
        raise PackError("draw_each_player lacks its checked source ability")
    count = effect.get("count")
    if not _positive(count):
        raise PackError("draw_each_player requires a positive integer count")
    keys = set(effect)
    if keys == {"op", "count"} and not targets:
        return {"op": "draw_each_player", "amount": count}
    if (keys == {"op", "players", "count"}
            and effect.get("players") == ["$controller", "$target.0"]
            and targets == ["opponent_player"]):
        return {"op": "sequence", "body": [
            {"op": "draw", "amount": count},
            {"op": "draw_for", "amount": count, "recipient": {"announced_target": {"slot": 0}}},
        ]}
    raise PackError("draw_each_player uses an unrepresented player scope or target binding")


def lower_transform(context, effect, targets):
    """Fail-closed lowerer for transform until native double-faced transform executes."""
    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "transform"):
        return None
    ability = context.current_ability
    if ability is None or ability.active_zone != "battlefield":
        raise PackError("transform requires a checked battlefield source ability")
    if targets or effect.get("card") != "$source.zone_object":
        raise PackError("transform requires an untargeted $source.zone_object operand")
    if len(getattr(context.program, "faces", ())) < 2:
        raise PackError("transform requires a multi-face CardProgram")
    raise PackError("transform operation requires native double-faced transform execution in rules-runtime")


def lower_madness_cast_choice(context, effect, targets):
    """Fail-closed lowerer for madness_cast_choice."""
    from quorune.madness import MADNESS_CAPABILITY_ID, MADNESS_CHOICE_OPERATION

    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != MADNESS_CHOICE_OPERATION):
        return None
    ability = context.current_ability
    if ability is None or MADNESS_CAPABILITY_ID not in ability.capability_dependencies or targets:
        raise PackError("madness_cast_choice lacks its madness capability or has unexpected targets")
    raise PackError("madness_cast_choice requires native madness exile-cast choice execution in rules-runtime")


def lower_untap_source(context, effect, targets):
    """Lower self-untap on battlefield triggers/activations (e.g. Thermo-Alchemist) to untap_source."""
    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "untap" or targets):
        return None
    ability = context.current_ability
    if (ability is None or ability.active_zone != "battlefield" or ability.event == "resolve"
            or effect != {"op": "untap", "card": "$source.zone_object"}):
        return None
    if "permanent.untap.effect" not in ability.capability_dependencies:
        raise PackError("untap_source lacks permanent.untap.effect capability")
    return {"op": "untap_source"}


def lower_optional_mana_payment(context, effect, targets):
    """Fail-closed lowerer for offer_optional_mana_payment."""
    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "offer_optional_mana_payment"):
        return None
    ability = context.current_ability
    if (ability is None or effect.get("player") != "$controller"
            or ("schema_version" in effect and type(effect["schema_version"]) is not int)):
        raise PackError("offer_optional_mana_payment lacks its checked controller or typed schema_version")
    del targets
    raise PackError("offer_optional_mana_payment requires native optional mana payment execution in rules-runtime")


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
        if op == "exile_public_graveyard_card_result":
            from .public_zone import lower_exile_public_graveyard_card_result
            if (lowered := lower_exile_public_graveyard_card_result(context, effect, targets)) is not None:
                return lowered
        elif op == "move_public_zone_set":
            from .public_zone import lower_move_public_zone_set
            if (lowered := lower_move_public_zone_set(context, effect, targets)) is not None:
                return lowered
        elif op == "reanimate_targets":
            from .public_zone import lower_reanimate_targets
            if (lowered := lower_reanimate_targets(context, effect, targets)) is not None:
                return lowered
        elif op == "linked_exile_return":
            from .public_zone import lower_linked_exile_return
            if (lowered := lower_linked_exile_return(context, effect, targets)) is not None:
                return lowered
        elif op == "create_token":
            from .allocated_damage import lower_created_token_fights
            if (lowered := lower_created_token_fights(context, effect, targets)) is not None:
                return lowered
    if context is not None and context.schema_version >= 5:
        from .private_sequence import lower as lower_private_sequence
        from .target_followon import lower as lower_target_followon

        for lower_body in (lower_target_followon, lower_private_sequence):
            result = lower_body(context, effect, targets)
            if result is not None:
                return result
        if op == "grant_declaration_restriction_until_end_of_turn":
            from .combat_restrictions import lower_grant_declaration_restriction
            if (result := lower_grant_declaration_restriction(context, effect, targets)) is not None:
                if isinstance(result, dict) and result.get("subject") == "source":
                    return {"op": "grant_self_declaration_restriction", "restriction": result["restriction"]}
                return result
    if context is not None and context.schema_version >= 4:
        from .library import lower as lower_library
        from .ordered import lower as lower_ordered

        for lower_body in (lower_library, lower_ordered):
            ordered = lower_body(context, effect, targets)
            if ordered is not None:
                return ordered
        if op == "surveil":
            from .library import lower_surveil
            if (ordered := lower_surveil(context, effect, targets)) is not None:
                return ordered
        elif op == "mill":
            from .library import lower_mill
            if (ordered := lower_mill(context, effect, targets)) is not None:
                instruction = ordered.get("instruction")
                if isinstance(instruction, dict) and instruction.get("kind") == "mill":
                    if instruction.get("player") == "controller" and set(instruction) == {"kind", "player", "count"}:
                        return {"op": "library", "instruction": {"kind": "mill", "count": instruction["count"]}}
                    if "player" in instruction or "scope" in instruction:
                        raise PackError(
                            "targeted or scoped mill requires player/scope fields on "
                            "LibraryInstruction::Mill in rules-runtime"
                        )
                return ordered
        elif op == "explore":
            from .library import lower_explore
            if (ordered := lower_explore(context, effect, targets)) is not None:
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
    if op == "place_counters":
        return lower_place_counters(context, effect, targets)
    if context is not None and context.schema_version >= 6:
        if op == "remove_all_counters":
            return lower_remove_all_counters(context, effect, targets)
        if op == "draw_each_player":
            return lower_draw_each_player(context, effect, targets)
        if op == "transform":
            return lower_transform(context, effect, targets)
        if op == "madness_cast_choice":
            return lower_madness_cast_choice(context, effect, targets)
        if op == "untap":
            return lower_untap_source(context, effect, targets)
        if op == "offer_optional_mana_payment":
            return lower_optional_mana_payment(context, effect, targets)
    if op == "counter_stack_target" and _fields(effect, "op", "stack"):
        stack = targets[0].get("stack_spell") if len(targets) == 1 and isinstance(targets[0], dict) else None
        if (effect["stack"] == "$target.0" and isinstance(stack, dict) and stack.get("exclude_self") is True
                and (set(stack) == {"exclude_self"} or context is not None and context.schema_version >= 5)) :
            if context is None or not _spell_source(context.current_ability):
                raise PackError("stack counter requires a resolving spell source")
            return {"op": "counter_stack_target", "target": 0}
    if op in ("grant_keyword_until_end_of_turn", "modify_stats_until_end_of_turn"):
        return _lower_target_modifier(context, effect, targets, legacy=legacy)
    if op == "apply_source_characteristics_until_end_of_turn" and context is not None and context.schema_version >= 3:
        return _lower_source_modifier(context, effect, targets)
    if op == "modify_all_matching_permanents_until_end_of_turn":
        has_keywords = _fields(effect, "op", "predicate", "power", "toughness", "keywords")
        stat_only = _fields(effect, "op", "predicate", "power", "toughness")
        if not targets and (has_keywords or stat_only):
            raw_keywords = effect["keywords"] if has_keywords else []
            modifier = _modifier(effect["power"], effect["toughness"], _keywords(raw_keywords))
            if modifier is not None:
                version = context.schema_version if context is not None else 3
                predicate = lower_object_predicate(effect["predicate"], zones=["battlefield"], schema_version=version)
                return {"op": "modify_selection", "predicate": predicate, "modifier": modifier}
    if op == "create_token" and not targets:
        if (type(effect.get("quantity")) is int
                and "created_token_attack_this_combat" not in effect
                and "created_token_haste_version" not in effect):
            return lower_fixed_token(context, effect)
        return lower_creature_token(context, effect)
    return None
