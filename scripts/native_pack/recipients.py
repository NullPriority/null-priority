"""Lower exact recipient-scoped CardProgram V2 instructions."""

from .context import PackError
from .predicates import lower_object_predicate
from .quantities import amount_binding_id, lower_amount
from .targets import is_permanent_target_list
from .tokens import lower_fixed_token


_ENTRY_OR_CAST = {"spell.cast", "creature.enter", "creature.dies", "creature.dies.self", "land.enter"}
_CONTROLLER_RELATIONS = {"any": "any", "you": "context_controller", "opponents": "opponent"}
_TARGET_CONTROLLER = {"index": 0, "kind": "target_controller_information", "schema_version": 1}


def _fixed_amount(value):
    if type(value) is not int or not 0 < value < 2**31:
        raise PackError("scoped effect requires a supported positive fixed amount")
    return {"fixed": value}


def _batch_amount(context, value):
    if not isinstance(value, dict):
        return _fixed_amount(value)
    amount = lower_amount(value, schema_version=context.schema_version)
    if amount == {"captured": "announced_x"}:
        from .amount_binding import require_announced_x

        require_announced_x(context)
    elif not set(amount) <= {"source_stat", "public_query"}:
        raise PackError("batch requires a represented source stat or public query")
    binding = amount_binding_id(value)
    if binding is not None and sum(
        amount_binding_id(node.get("amount")) == binding for node in context.current_ability.effects
    ) != 1:
        raise PackError("batch amount does not have one closed binding")
    return amount


_TOKEN_SOURCE_EVENTS = {
    ("resolve", "stack"),
    ("activate", "battlefield"),
    ("permanent.enter.self", "battlefield"),
    ("permanent.enter", "battlefield"),
    ("artifact.enter", "battlefield"),
    ("permanent.leave", "battlefield"),
    ("permanent.leave.self", "battlefield"),
    ("creature.attacks", "battlefield"),
    ("step.begin", "battlefield"),
    ("card.drawn", "battlefield"),
    ("card.second_draw", "battlefield"),
    *((event, "battlefield") for event in _ENTRY_OR_CAST),
}


def _resolving_source(context, *, self_entry=False, allow_activated=False, allow_token_activation=False):
    ability = context.current_ability
    if ability is None:
        raise PackError("scoped effect lost its declared source ability")
    if ability.event == "resolve" and ability.active_zone == "stack":
        return ability
    if (ability.event in _ENTRY_OR_CAST and ability.active_zone == "battlefield"
            and "current_ability_fragment_required" in ability.coverage):
        return ability
    if (self_entry and context.schema_version >= 4
            and (ability.event, ability.active_zone) == ("permanent.enter.self", "battlefield")
            and "trigger.event.normalized_zone_change" in ability.capability_dependencies):
        return ability
    if (allow_activated and context.schema_version >= 6
            and (ability.event, ability.active_zone) == ("activate", "battlefield")
            and "damage.source.stack_current_or_lki" in ability.capability_dependencies):
        return ability
    if (allow_token_activation and context.schema_version >= 6
            and (ability.event, ability.active_zone) == ("activate", "battlefield")
            and "token.creation.fixed_definition" in ability.capability_dependencies):
        return ability
    raise PackError("scoped effect requires a resolving spell or an admitted occurrence source frame")


def _battlefield(group, *, destruction=False):
    if not isinstance(group, dict):
        raise PackError("scoped permanent set requires its complete typed selector")
    expected = {"controller_relation", "target_controller", "query"}
    expected.add("exclude_source" if destruction else "kind")
    if set(group) != expected or group["target_controller"] is not None:
        raise PackError("scoped permanent set has an unsupported controller or selector field")
    raw_relation = group["controller_relation"]
    relation = _CONTROLLER_RELATIONS.get(raw_relation) if type(raw_relation) is str else None
    if relation is None or (not destruction and group["kind"] != "permanents"):
        raise PackError("scoped permanent set lacks a represented relation")
    excludes_source = group["exclude_source"] if destruction else None
    if excludes_source is not None and type(excludes_source) is not bool:
        raise PackError("scoped permanent set has a malformed source exclusion")
    predicate = lower_object_predicate(
        group["query"],
        zones=["battlefield"],
        controller=relation,
        exclude_source=excludes_source,
    )
    return {"battlefield": {"predicate": predicate}}


def _lower_damage(context, effect, targets):
    v6 = context.schema_version >= 6
    ability = _resolving_source(context, self_entry=v6, allow_activated=v6)
    if (targets or effect.get("source") != "$source"
            or "damage.source.stack_current_or_lki" not in ability.capability_dependencies):
        raise PackError("scoped damage lacks its checked source or has an extra target")
    if effect["op"] == "damage_each_opponent" and set(effect) == {"op", "source", "amount"}:
        recipients = ["opponents"]
    elif effect["op"] == "damage_fixed_set" and set(effect) == {"op", "source", "amount", "groups"}:
        groups = effect["groups"]
        if not isinstance(groups, list):
            raise PackError("scoped damage lacks its ordered recipient groups")
        if len(groups) == 1:
            recipients = [_battlefield(groups[0])]
        elif len(groups) == 2 and groups[0] == {"kind": "players", "relation": "opponents"}:
            recipients = ["opponents", _battlefield(groups[1])]
        else:
            raise PackError("scoped damage requires one permanent set or disjoint opponents and permanents")
    else:
        raise PackError("scoped damage has an unrepresented source, recipient, or quantity rider")
    return {"op": "damage_batch", "batch": {"amount": _batch_amount(context, effect["amount"]), "recipients": recipients}}


def _lower_life(context, effect, targets):
    _resolving_source(context, self_entry=(context.schema_version >= 6))
    if targets:
        raise PackError("opponents life batch cannot bind additional targets")
    op = effect["op"]
    if op == "life_loss_then_gain_actual":
        if (set(effect) != {"op", "player", "amount", "schema_version"}
                or effect["player"] != "$controller"
                or type(effect["schema_version"]) is not int or effect["schema_version"] != 1):
            raise PackError("actual-loss gain requires the checked controller and recipient scope")
        # Devotion and other live quantities remain closed until the shared
        # quantity producer supplies this exact expression.
        gain = {"committed_loss": {"recipient": "controller"}}
    elif set(effect) == {"op", "amount"}:
        gain = "none" if op == "lose_life_each_opponent" else {
            "simultaneous": {"amount": _fixed_amount(effect["amount"]), "recipient": "controller"},
        }
    else:
        raise PackError("opponents life batch has an unrepresented loss or gain rider")
    return {"op": "life_batch", "batch": {
        "amount": _batch_amount(context, effect["amount"]),
        "losers": "opponents",
        "gain": gain,
    }}


def lower_lose_life(context, effect, targets):
    """Lower closed V6 lose_life instructions into canonical life_batch operands."""
    if (context is None or context.schema_version < 6 or not isinstance(effect, dict)
            or effect.get("op") != "lose_life"):
        return None
    ability = context.current_ability
    if ability is None:
        raise PackError("lose_life lacks its checked source ability")
    if set(effect) == {"op", "scope", "amount"} and effect["scope"] == "each_opponent":
        if targets:
            raise PackError("each-opponent lose_life cannot bind additional targets")
        _resolving_source(context, self_entry=True)
        return {"op": "life_batch", "batch": {
            "amount": _batch_amount(context, effect["amount"]),
            "losers": "opponents",
            "gain": "none",
        }}
    if set(effect) != {"op", "player", "amount"}:
        raise PackError("lose_life requires exact player and amount operands")
    raw_amount = effect["amount"]
    if isinstance(raw_amount, dict):
        amount = lower_amount(raw_amount, schema_version=context.schema_version)
        if amount == {"captured": "announced_x"}:
            from .amount_binding import require_announced_x

            require_announced_x(context)
        elif not set(amount) <= {"source_stat", "public_query"}:
            raise PackError("lose_life requires a represented fixed, source stat, or public query amount")
    else:
        amount = _fixed_amount(raw_amount)
    player = effect["player"]
    if player == "$controller":
        if len(targets) > 1:
            raise PackError("controller lose_life supports at most one parent target scope")
        loser = "controller"
    elif player == "$target.0":
        if targets not in (["player"], ["opponent_player"]):
            raise PackError("targeted lose_life requires one announced player target")
        loser = {"announced_target": {"slot": 0}}
    else:
        raise PackError("lose_life requires $controller or $target.0 player recipient")
    return {"op": "life_batch", "batch": {"amount": amount, "losers": loser, "gain": "none"}}


def _regeneration(effect):
    if "regeneration_prohibited" not in effect:
        return "allowed"
    if effect["regeneration_prohibited"] is not True:
        raise PackError("destruction regeneration marker requires explicit prohibition")
    return "prohibited"


def _lower_destroy(context, effect, targets):
    ability = context.current_ability
    selected_source_sacrifice = (
        context.schema_version >= 5 and ability is not None
        and (ability.event, ability.active_zone) == ("activate", "battlefield")
        and (ability.cost_schema or {}).get("sacrifice_source") is True
        and "activation.source_zone_change.fixed" in ability.capability_dependencies
        and effect.get("op") == "destroy" and is_permanent_target_list(targets)
    )
    if not selected_source_sacrifice:
        _resolving_source(context, self_entry=True)
    regeneration = _regeneration(effect)
    keys = set(effect) - {"regeneration_prohibited"}
    if effect["op"] == "destroy_all":
        if keys != {"op", "set", "source"} or targets or effect["source"] != "$source":
            raise PackError("destruction batch requires its exact public set and source")
        recipient = _battlefield(effect["set"], destruction=True)
    else:
        if keys != {"op", "card"} or effect["card"] != "$target.0" or not is_permanent_target_list(targets):
            raise PackError("targeted destruction requires the exact announced permanent")
        recipient = {"announced_target": {"slot": 0}}
    return {"op": "destruction_batch", "batch": {"recipients": recipient, "regeneration": regeneration}}


def _lower_controller_token(context, effect, targets):
    ability = _resolving_source(context, self_entry=(context.schema_version >= 6),
                                allow_token_activation=(context.schema_version >= 6))
    controller = effect["controller"]
    index = context.current_instruction_index
    if (controller != _TARGET_CONTROLLER
            or type(controller.get("index")) is not int or type(controller.get("schema_version")) is not int
            or not is_permanent_target_list(targets) or type(index) is not int or not 1 <= index < len(ability.effects)
            or "resolution.target_controller_information" not in ability.capability_dependencies):
        raise PackError("token result requires a proved target-controller and exact incarnation binding")
    prefix = ability.effects[index - 1]
    if (ability.effects[index] != effect or not isinstance(prefix, dict)
            or prefix.get("op") != "destroy" or prefix.get("card") != "$target.0"
            or set(prefix) - {"regeneration_prohibited"} != {"op", "card"}):
        raise PackError("target-controller token lacks the preceding bound destruction")
    _regeneration(prefix)
    # Token facts remain in the one derivative owner. This temporary copy
    # strips only the separately represented recipient before deriving it.
    token = lower_fixed_token(context, {**effect, "controller": "$controller"})
    if token is None:
        raise PackError("target-controller result has no complete derivative token")
    return {**token, "recipient": {"target_controller": {"slot": 0}}}


def _admitted_optional_draw_source(context, ability):
    from .triggers import lower as lower_trigger

    if (context.schema_version < 6 or ability.active_zone != "battlefield"
            or ability.target_schema is not None):
        return False
    # Use the same checked producer that supplied the ability envelope.
    # A free draw uses the controller frozen on that actual trigger occurrence.
    header = lower_trigger(context, ability)
    return header is not None and header["kind"] == "triggered"


def _lower_optional(context, effect, targets):
    from .instructions import lower as lower_instruction

    ability = context.current_ability
    if ability is None:
        raise PackError("scoped effect lost its declared source ability")
    if (set(effect) != {"op", "player", "effects"} or effect["player"] != "$controller"
            or "effect.choice.optional_fixed" not in ability.capability_dependencies):
        raise PackError("optional instruction needs a proved controller and free offered body")
    children = effect["effects"]
    if not isinstance(children, list) or len(children) != 1 or not isinstance(children[0], dict):
        raise PackError("optional instruction needs exactly one closed child")
    child_op = children[0].get("op")
    trigger_draw = not targets and child_op == "draw" and _admitted_optional_draw_source(context, ability)
    if not trigger_draw:
        _resolving_source(context, self_entry=True)
    if targets:
        if (context.schema_version < 4 or (ability.event, ability.active_zone) != ("permanent.enter.self", "battlefield")
                or ability.target_schema != {"categories": ["permanent"], "count": 1,
                                             "types_any": ["artifact", "enchantment"], "zones": ["battlefield"]}
                or children[0] != {"card": "$target.0", "op": "destroy"}
                or "permanent.destroy.effect" not in ability.capability_dependencies):
            raise PackError("targeted optional instruction requires one checked artifact-or-enchantment destruction")
    elif child_op not in {"draw", "life"}:
        raise PackError("untargeted optional instruction requires a fixed private draw or life child")
    child_context = context.for_child("optional", 0) if context.schema_version >= 4 else context
    child = lower_instruction(child_context, children[0], targets)
    if child is None:
        raise PackError("optional instruction child is outside the exact fixed form")
    return {"op": "optional_controlled", "optional": {"actor": "controller", "body": [child]}}


def lower(context, effect, targets):
    """Called by the single instruction producer after ordinary target lowering."""
    if context is None or context.schema_version < 3 or not isinstance(effect, dict):
        return None
    op = effect.get("op")
    if op in {"damage_each_opponent", "damage_fixed_set"}:
        return _lower_damage(context, effect, targets)
    if op in {"drain_each_opponent", "lose_life_each_opponent", "life_loss_then_gain_actual"}:
        return _lower_life(context, effect, targets)
    if op == "lose_life" and context.schema_version >= 6:
        return lower_lose_life(context, effect, targets)
    if op in {"destroy", "destroy_all"}:
        return _lower_destroy(context, effect, targets)
    if op == "create_token":
        if isinstance(effect.get("controller"), dict):
            return _lower_controller_token(context, effect, targets)
        ability = context.current_ability
        if (not targets and ability is not None
                and (ability.event, ability.active_zone) in _TOKEN_SOURCE_EVENTS
                and type(effect.get("quantity")) is int
                and "created_token_attack_this_combat" not in effect
                and "created_token_haste_version" not in effect):
            return lower_fixed_token(context, effect)
        return None
    if op == "offer_optional_effect":
        return _lower_optional(context, effect, targets)
    return None
