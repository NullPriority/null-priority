from ..replacement.immutable import thaw_value


CAPABILITY = "mana.production.fixed_resolution_turn_retained"
ATTACK_CAPABILITY = "mana.production.source_attack_turn_retained"
ATTACK_LIFE_CAPABILITY = "mana.production.source_attack_turn_retained_and_life"
ATTACK_LIFE_MECHANIC = "fixed-source-attack-retained-mana-and-life"
ATTACK_LIFE_PRINTED_EFFECT = "add {w}{w}{w} and you gain 3 life. until end of turn, you don't lose this mana as steps and phases end."
RETENTION = "end_of_turn"
EVENT_CONDITION = {"field": "controller", "op": "eq", "value": "$source.controller"}
PRINTED_EFFECT = "add {r}. until end of turn, you don't lose this mana as steps and phases end."
ATTACK_EVENT_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
ATTACK_PRINTED_EFFECT = "add {r}{r}{r}{g}{g}{g}. until end of turn, you don't lose this mana as steps and phases end."


ATTACKER_POWER = "mana.production.retained_attacker_power"


def attacker_condition():
    from .event_damage_sources import EQUIPPED_ATTACK_POWER_CONDITION

    return {"any": [ATTACK_EVENT_CONDITION, EQUIPPED_ATTACK_POWER_CONDITION]}


def attacker_effect():
    return {**effect(), "color": "G", "amount": "original_attacker_power"}



def effect():
    return {"op": "mana", "player": "$controller", "color": "R", "amount": 1,
            "source": "$source", "retain_until": RETENTION}


def retained_event_mana(event, condition):
    upkeep = {"field": "step", "op": "eq", "value": "upkeep"}
    controller = {"field": "player", "op": "eq", "value": "$source.controller"}
    if event == "creature.dies.self" and condition is None:
        return {**effect(), "color": "C", "amount": 8}
    if event == "step.begin":
        if thaw_value(condition) == {"all": [controller, upkeep]}:
            return {**effect(), "color": "G"}
        if thaw_value(condition) == {"all": [upkeep]}:
            return {**effect(), "color": "G", "amount": 3, "player": "$context.player"}
    return None


def artifact_upkeep_mana():
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec

    count = CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",)),
    )
    return {**effect(), "color": "C", "amount": PublicQueryAmountSpec(count).to_dict(),
            "spend_restriction": "nonartifact_spell_prohibited"}


def attack_effects():
    return tuple({**effect(), "color": color, "amount": 3} for color in ("R", "G"))


def attack_life_effects():
    mana = {**effect(), "color": "W", "amount": 3}
    life = {"op": "life", "player": "$controller", "delta": 3}
    return mana, life


def retained_choice_mode(event, condition):
    if event == "damage.dealt.self":
        from .event_player_targets import is_source_combat_damage_player_binding

        if is_source_combat_damage_player_binding(event, condition):
            return "combat_damage"
    if thaw_value(condition) == ATTACK_EVENT_CONDITION:
        return {"creature.attacks": "attack", "permanent.turned_face_up": "face_up"}.get(event)
    return None


def program_dependencies(program):
    if (getattr(program, "active_zone", None) != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Turn-retained mana requires its complete untargeted battlefield trigger")
    scope = (program.event, thaw_value(program.event_condition), thaw_value(program.effects))
    if len(program.effects) == 1 and program.effects[0].get("op") == "choose_mana":
        from ..resolution_mana_model import RetainedColorChoice, resolution_mana_choice_dependencies

        spec = RetainedColorChoice.decode(program.effects[0])
        if (program.trigger_limit is not None
                or retained_choice_mode(program.event, program.event_condition) != (
                    "attack" if spec.mode == "attacking_power" else spec.mode)):
            raise ValueError("Retained color choice requires its original event")
        return ("mana.production.fixed_resolution", *resolution_mana_choice_dependencies(program.effects[0]))
    if scope == ("creature.attacks", attacker_condition(), [attacker_effect()]) and program.trigger_limit is None:
        return (ATTACKER_POWER, "mana.production.fixed_resolution")
    expected = retained_event_mana(program.event, program.event_condition)
    if (program.event == "step.begin" and expected == {**effect(), "color": "G"}
            and program.trigger_limit is None and scope[2] == [artifact_upkeep_mana()]):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from .public_quantity_mana_shapes import public_quantity_mana_node_capabilities

        required = public_quantity_mana_node_capabilities(
            effects=program.effects, target_schema=None, mechanic_ids=program.coverage,
        )
        if not required or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage:
            raise ValueError("The retained artifact amount needs its typed public count")
        return required
    if (expected and scope[2] == [expected] and type(program.effects[0]["amount"]) is int
            and program.trigger_limit is None):
        return (CAPABILITY, "mana.production.fixed_resolution")
    if scope == ("spell.cast", EVENT_CONDITION, [effect()]):
        return (CAPABILITY, "mana.production.fixed_resolution")
    if scope == ("creature.attacks", ATTACK_EVENT_CONDITION, [effect()]) and program.trigger_limit is None:
        return (CAPABILITY, "mana.production.fixed_resolution")
    if scope == ("creature.attacks", ATTACK_EVENT_CONDITION, list(attack_effects())) and program.trigger_limit is None:
        return (ATTACK_CAPABILITY, "mana.production.fixed_resolution")
    if scope == ("creature.attacks", ATTACK_EVENT_CONDITION, list(attack_life_effects())) and program.trigger_limit is None:
        return (ATTACK_LIFE_CAPABILITY, ATTACK_CAPABILITY, "mana.production.fixed_resolution", "life.change.effect")
    raise ValueError("Turn-retained mana requires an exact supported event and bundle")


def validate_resolution(host, instruction, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource

    source = ResolutionEffectSource.from_effect(instruction)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Turn-retained mana lost its original resolving cast trigger")
    program = host.semantics.get(item.semantic_key)
    if program is None:
        raise ValueError("Turn-retained mana requires its compiled trigger")
    from ..discard_result_model import RETAINED_DISCARD, retained_discard_effect

    if thaw_value(program.effects) == [retained_discard_effect()]:
        from .discard_result_shapes import event_player_discard_result_runtime_dependencies

        required = event_player_discard_result_runtime_dependencies(program)
        # The authenticated discard continuation emits one lot from the selected
        # count. Draw replacements must never change that quantity.
        if (RETAINED_DISCARD not in required or not set(required) <= set(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or item.kind != "triggered_ability" or program.trigger_limit is not None
                or item.context.get("event") != "damage.dealt" or item.context.get("combat") is not True
                or not (item.context.get("target_kind") == "player" or (item.context.get("target_kind") == "permanent"
                        and "planeswalker" in item.context.get("target_types", ())))
                or instruction.get("color") != "R" or instruction.get("player") != actor
                or instruction.get("spend_restriction") is not None
                or type(instruction.get("amount")) is not int or instruction["amount"] <= 0
                or source.card_ref != instruction.get("source")):
            raise ValueError("Discard mana lost its original combat damage result")
        return
    required = program_dependencies(program)
    if ATTACKER_POWER in required or program.effects[0].get("production") == "attacking_power":
        from ..semantic_runtime.stack_effect_binding import _bind_event_resolution_results

        _, bound = _bind_event_resolution_results(host, item, program.effects[0])
        if not bound:
            raise ValueError("Missing retained attack power")
    if program.effects[0].get("op") == "choose_mana":
        from ..resolution_mana_model import MANA_COLORS, retained_amount

        mode = program.effects[0]["production"]
        occurrence = item.context
        committed = None
        if mode == "combat_damage":
            if (occurrence.get("event") != "damage.dealt" or occurrence.get("combat") is not True
                    or occurrence.get("target_kind") != "player" or not occurrence.get("target")
                    or occurrence["target"] != occurrence.get("player")):
                raise ValueError("Missing source combat damage to a player")
            committed = occurrence.get("amount")
        elif occurrence.get("event") != program.event:
            raise ValueError("Missing original retained mana occurrence")
        if mode == "attacking_power":
            from ..resolution_mana_model import RetainedColorChoice

            # The choice handler validates the total before emitting per-color lots.
            spec = RetainedColorChoice.printed(mode)
            if (instruction.get("spend_restriction") != spec.spend_restriction
                    or type(instruction.get("amount")) is not int or not 0 < instruction["amount"] <= bound["amount"]):
                raise ValueError("Invalid spell-only attacking power allocation")
        if (not host.semantic_program_is_current_trusted(program) or instruction.get("player") != actor
                or instruction.get("color") not in MANA_COLORS
                or (mode != "attacking_power" and instruction.get("spend_restriction") is not None)
                or type(instruction.get("amount")) is not int
                or (mode != "attacking_power" and instruction["amount"] != retained_amount(mode, committed))
                or source.card_ref != instruction.get("source")):
            raise ValueError("Retained color mana changed its original production")
        return
    with_life = ATTACK_LIFE_CAPABILITY in required
    event_mana = retained_event_mana(program.event, program.event_condition)
    if item.kind != "triggered_ability" and not with_life and not event_mana:
        raise ValueError("Retained mana requires its original resolving trigger")
    if event_mana:
        occurrence = item.context
        if program.event == "creature.dies.self":
            identity = occurrence.get("card_object_identity")
            matches = (occurrence.get("event") == "creature.dies" and occurrence.get("from") == "battlefield"
                       and identity and identity == occurrence.get("source_logical_object_id"))
        else:
            matches = occurrence.get("event") == "step.begin" and occurrence.get("step") == "upkeep"
        if not matches or not host.semantic_program_is_current_trusted(program):
            raise ValueError("Retained mana lost its original upkeep or death trigger")
        recipient = actor if event_mana["player"] == "$controller" else item.context.get("player")
        if program.effects[0].get("spend_restriction") == "nonartifact_spell_prohibited":
            amount = instruction.get("amount")
            if type(amount) is not int or amount < 0:
                raise ValueError("The retained artifact count must be a nonnegative integer")
            allowed = (("C", amount, actor, "nonartifact_spell_prohibited"),)
        else:
            allowed = ((event_mana["color"], event_mana["amount"], recipient, None),)
    elif program.event == "creature.attacks":
        source_id = item.source_object_id
        source_present = source_id in host.state.cards
        if (item.context.get("event") != "creature.attacks" or not source_id
                or source.object_id != (source_id if source_present else None)
                or not host.semantic_program_is_current_trusted(program)):
            raise ValueError("Turn-retained attack mana lost its original trusted attacking source")
        allowed = tuple((e["color"], e["amount"], actor, None) for e in program.effects if e["op"] == "mana")
        if ATTACKER_POWER in required:
            allowed = (("G", bound["amount"], actor, None),)
    else:
        allowed = (("R", 1, actor, None),)
    if (instruction.get("color"), instruction.get("amount"), instruction.get("player"),
            instruction.get("spend_restriction")) not in allowed:
        raise ValueError("Turn-retained mana changed its exact controller and output")


FIGHT_EXCESS_RED_FIELD = "fight_excess_red_version"
TURN_POOL_COLOR_FIELD = "turn_pool_color_retention_version"
FIGHT_EXCESS_RED_CAPABILITY = "mana.production.fight_excess_red"
TURN_POOL_COLOR_CAPABILITY = "mana.pool.turn_color_retention"


def turn_pool_red_instruction():
    return {"op": "mana", "player": "$controller", "color": "R", "amount": 0,
            TURN_POOL_COLOR_FIELD: 1}


def _exact_turn_pool_red_instruction(instruction, *, player):
    expected = {**turn_pool_red_instruction(), "player": player}
    payload = {key: value for key, value in instruction.items() if key != "_runtime_source"}
    return (payload == expected and type(payload.get(TURN_POOL_COLOR_FIELD)) is int
            and type(payload.get("amount")) is int)


def uses_fight_excess_red(effects):
    return any(FIGHT_EXCESS_RED_FIELD in effect or TURN_POOL_COLOR_FIELD in effect for effect in effects)


def fight_excess_red_node_dependencies(effects, target_schema, mechanics):
    from ..replacement.immutable import FrozenMap
    from .creature_power_damage_capability_shapes import fixed_creature_power_damage_node_capabilities

    if len(effects) != 2 or not _exact_turn_pool_red_instruction(effects[1], player="$controller"):
        raise ValueError("Fight excess mana requires the original two ordered spell instructions")
    fight = dict(effects[0])
    version = fight.pop(FIGHT_EXCESS_RED_FIELD, None)
    target = thaw_value(FrozenMap(target_schema)) if target_schema is not None else None
    required = fixed_creature_power_damage_node_capabilities(
        effects=(fight,), target_schema=target, mechanic_ids=mechanics,
    )
    groups = target.get("groups", ()) if isinstance(target, dict) else ()
    if (type(version) is not int or version != 1 or fight.get("kind") != "fight" or not required
            or len(groups) != 2 or [group.get("controller_relation") for group in groups] != ["you", "opponent"]
            or any(group.get("count") != 1 for group in groups)):
        raise ValueError("Fight excess mana lost its controlled-versus-opponent fight")
    return (*required, FIGHT_EXCESS_RED_CAPABILITY, TURN_POOL_COLOR_CAPABILITY, "mana.production.fixed_resolution")


def fight_excess_red_program_dependencies(program):
    if not uses_fight_excess_red(program.effects):
        return ()
    if (program.event != "resolve" or program.active_zone != "stack"
            or program.handlers or program.cost_schema is not None):
        raise ValueError("Fight excess mana requires its original resolving spell")
    return fight_excess_red_node_dependencies(program.effects, program.target_schema, program.coverage)


def apply_turn_pool_red(host, effect, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..mana_provenance import TURN_POOL_COLOR_STAT

    marker = ResolutionEffectSource.from_effect(effect)
    item = next((item for item in host.state.stack if item.ref == marker.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not fight_excess_red_program_dependencies(program)
            or not _exact_turn_pool_red_instruction(effect, player=actor)):
        raise ValueError("Turn red retention requires its original resolving spell")
    host.state.players[actor].stats[TURN_POOL_COLOR_STAT] = host.state.turn_sequence
