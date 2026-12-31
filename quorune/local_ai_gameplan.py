"""Build overlapping deck plans from typed mechanics and anonymous supply counts.

Card names and oracle identifiers play no part in this scoring. A plan is a
prior for comparing completed choices. It never changes engine admission.
"""
from __future__ import annotations

from collections.abc import Mapping

from .local_ai_forecast import counter_value, visible_ops
from .local_ai_observation import keywords, number
from .local_ai_scoring import COUNTERS, REMOVAL


def program_signals(program):
    """Only inspect the released program, without consulting the enclosing registry."""
    from .reveal_until_library_selection_model import CHOSEN_NAME_REVEAL_VERSION, REVEAL_UNTIL_OPERATION
    from .variable_library_selection_model import uses_devotion_library_win

    tags = set()
    for effect in program.effects:
        op = effect["op"]
        if (program.event == "permanent.enter.self" and uses_devotion_library_win(effect)
                and effect.get("player") == "$controller"):
            tags.add("empty_win")
        if (program.event == "resolve" and op == REVEAL_UNTIL_OPERATION and effect.get("schema_version") == CHOSEN_NAME_REVEAL_VERSION
                and effect.get("player") == "$controller"):
            tags.add("name_exile")
        if program.event == "resolve" and op == "exile_library_top_until_same_name" and effect.get("player") == "$controller":
            tags.add("repeated_exile")
        if op == "linked_exile_return" and effect.get("phase") == "exile":
            spec = effect.get("spec") or {}
            if isinstance(spec, Mapping) and spec.get("timing") in (
                    "immediate", "next_end_step", "owner_next_end_step", "next_combat"):
                tags.add("blink")
        if op == "create_token" and effect.get("controller") == "$controller":
            token = effect.get("characteristics") or {}
            if isinstance(token, Mapping):
                types = str(token.get("type_line") or "").casefold().split()
                if "creature" in types:
                    tags.add("token_body")
                if "artifact" in types:
                    tags.add("artifact_token")
                if token.get("activated_ability_profile") == "tap_sac_any_color_mana_v1":
                    tags.add("mana")
        if op == "search":
            query = effect.get("selector") or {}
            if not isinstance(query, Mapping):
                continue
            land = any("land" in (query.get(key) or ()) for key in ("types", "types_any", "types_all"))
            if effect.get("destination") == "battlefield" and (land or "basic" in (query.get("supertypes_all") or ())):
                tags.add("land_ramp")
            if effect.get("destination") in ("hand", "library_top") and not land:
                tags.add("find")
        if op == "mill" and effect.get("player") == "$controller":
            tags.add("self_mill")
        if op == "combat_damage_zone_result" and effect.get("action") == "grant_artifact_cast":
            tags.update(("artifact_payoff", "replay"))
        if op == "fixed_library_selection" and effect.get("repeat_revealed_top_hand_life") and (
                effect.get("life_loss") == "revealed_top_mana_value" and effect.get("player") == "$controller"):
            tags.add("life_draw")
    for handler in program.handlers:
        kind = handler.get("handler_id", "")
        if kind == "ability.trigger.storm.v1":
            tags.add("storm")
        if kind in ("permission.cast.source-granted-escape.v1", "casting.flashback.fixed-mana.v1"):
            tags.add("replay")
        if kind == "permission.cast.source-granted-escape.v1":
            tags.add("yard_engine")
        if kind.startswith(("rule.cast.prohibition.", "ability.static.declaration-cost.",
                            "ability.static.trigger-prohibition.", "rule.untap.restriction.")):
            tags.add("restriction")
        if kind.startswith(("replacement.token.quantity.", "replacement.counter.quantity.")):
            tags.add("multiply_tokens" if kind.startswith("replacement.token.") else "multiply_counters")
        if kind.startswith("ability.activated.mana.whole-hand-sacrifice."):
            tags.add("discard_hand")
        if kind.startswith("ability.activated.mana.public-quantity."):
            tags.add("scaling_mana")
    return tuple(sorted(tags))


def tags(card):
    """Mechanics on one card, counted at most once per category."""
    ops = visible_ops(card)
    types = set(card.get("t", "").casefold().split())
    keys = keywords(card)
    mana = number(card.get("mv"))
    result = types & {"land", "instant", "artifact", "sorcery", "enchantment", "creature", "equipment",
                      "aura", "planeswalker", "vehicle", "battle", "saga", "legendary"}
    if "land" not in types and mana <= 2:
        result.add("cheap")
        if "creature" in types:
            result.add("early_body")
    if "creature" in types:
        if mana >= 5:
            result.add("large_body")
        if keys & {"haste", "flying", "shadow", "menace", "trample", "double strike"}:
            result.add("pressure")
        if keys & {"flying", "reach", "deathtouch", "lifelink", "vigilance"}:
            result.add("guard")
    if "land" not in types and "creature" not in types:
        result.add("noncreature")
    if "instant" in types or "sorcery" in types:
        result.add("spell")
    rules = {
        "tokens": {"create_token", "create_creature_token", "create_treasure", "populate"},
        "counters": {"place_counters", "add_counter_selected", "double_counters_on_targets", "proliferate"},
        "sweep": {"_creature_sweep", "destroy_all", "move_public_zone_set"},
        "draw": {"draw", "draw_each_player", "offer_draw", "fixed_library_selection"},
        "loot": {"discard", "surveil", "discard_hand", "discard_whole_hands"},
        "return": {"reanimate", "reanimate_targets", "return_graveyard_card_to_owner_hand"},
        "life": {"life", "drain_each_opponent"},
        "burn": {"damage", "damage_fixed_set", "damage_each_opponent", "lose_life_each_opponent"},
        "blink": {"flicker", "exile_return"},
        "copy": {"copy_stack_item", "copy_spell", "copy_permanent", "copy_token"},
        "mill": {"mill", "mill_until"},
        "protect": {"phase_out_permanent", "create_damage_prevention_shield", "regenerate"},
        "cards_exiled": {"fixed_impulse_access", "exile_public_graveyard_card"},
        "wheel": {"discard_whole_hands"},
        "untap": {"untap"},
        "extra_turn": {"extra_turn", "take_extra_turn"},
        "alternate": {"win_game"},
        "team": {"modify_all_matching_permanents_until_end_of_turn", "pump_controlled_creatures"},
        "mana": {"mana", "create_treasure", "put_land_from_hand", "search_basic_land"},
    }
    for key, effects in rules.items():
        if ops.keys() & effects:
            result.add(key)
    if ops.keys() & COUNTERS:
        result.add("counterspell")
    if ops.keys() & (REMOVAL | {"bounce", "return_to_hand", "restrict_attached"}):
        result.add("answer")
    if "lifelink" in keys:
        result.add("life")
    if keys & {"infect", "toxic", "poisonous"}:
        result.add("poison")
    if keys & {"flashback", "escape", "unearth", "retrace", "disturb", "encore"}:
        result.add("replay")
    if "storm" in keys:
        result.add("storm")
    if keys & {"prowess", "magecraft"}:
        result.add("spell_payoff")
    for info in card.get("forecast", {}).values():
        result.update(info.get("plan_signals", ()))
        if info.get("compensation") and not info.get("tokens"):
            result.discard("tokens")
        if info.get("entry_answer"):
            result.add("answer")
        for field, role in (("sacrifice_outlet", "outlet"), ("return_price", "repeat"),
                            ("can_protect", "protect"), ("noncreature_cost", "restriction"),
                            ("damage_multiplier", "burn_payoff"), ("free_attach", "gear_payoff"),
                            ("equip_adjustment", "gear_payoff"), ("anthem", "team")):
            if info.get(field):
                result.add(role)
        if info.get("mana_source") and "land" not in types:
            result.add("mana")
        if info.get("sacrifices") and "creature" in types:
            result.add("sacrifice")
        if info.get("own_cast"):
            allowed = set(info.get("cast_types", ()))
            if not allowed or allowed & {"instant", "sorcery"}:
                result.add("spell_payoff")
            for t in allowed & {"artifact", "enchantment", "creature", "saga", "equipment", "legendary"}:
                result.add(t + "_payoff")
        event = info.get("trigger")
        tag = {"creature.dies": "death_payoff", "creature.dies.self": "dies",
               "permanent.sacrificed": "death_payoff", "permanent.enter.self": "enters",
               "permanent.enter": "entry_payoff", "creature.enter": "entry_payoff", "life.gained": "life_payoff",
               "land.enter": "land_payoff", "creature.attacks": "attack_payoff",
               "damage.dealt.self": "connect", "damage.dealt": "connect",
               "card.drawn": "draw_payoff", "card.second_draw": "draw_payoff",
               "counter.put": "counter_payoff", "token.create": "token_payoff"}.get(event)
        if tag and info.get("controller_event") is not False:
            result.add(tag)
        if info.get("payoffs"):
            for reason, *_ in info["payoffs"]:
                result.add("death_payoff" if reason in ("dies", "sacrifice") else "entry_payoff")
    if "self_mill" in result:
        result.add("loot")
    if "reanimate" in ops or "reanimate_targets" in ops:
        result.add("revive")
    if "land_ramp" in result:
        result.add("mana")
    if "multiply_counters" in result:
        result.add("counter_payoff")
    if "multiply_tokens" in result:
        result.add("token_payoff")
    if "mana" in result and "cheap" in result:
        result.add("fast_mana")
    if "instant" in result and "answer" in result:
        result.add("quick_answer")
    if result & {"name_exile", "repeated_exile"}:
        result.add("empty_library")
    if result & {"repeat", "replay"}:
        result.add("return")
    return frozenset(result)


# A plan can coexist with others. A source, a payoff and their approximate
# densities are more useful than forcing every list into one strategy.
# Each row names an input, its saturation count, an outcome and its count.
CONNECTIONS = {
    "fast_combat": ("early_body", 12, "pressure", 5),
    "evasive_damage": ("pressure", 9, "connect", 3),
    "attack_triggers": ("creature", 18, "attack_payoff", 4),
    "voltron": ("equipment", 6, "connect", 3),
    "ramp": ("mana", 9, "large_body", 6),
    "landfall": ("land_ramp", 4, "land_payoff", 3),
    "wide_board": ("token_body", 7, "team", 4),
    "artifact_tokens": ("artifact_token", 6, "artifact_payoff", 3),
    "token_engine": ("tokens", 6, "token_payoff", 3),
    "counters": ("counters", 9, "counter_payoff", 2),
    "equipment": ("equipment", 7, "gear_payoff", 2),
    "artifacts": ("artifact", 16, "artifact_payoff", 3),
    "enchantments": ("enchantment", 14, "enchantment_payoff", 3),
    "instant_sorcery": ("spell", 20, "spell_payoff", 3),
    "spell_chain": ("cheap", 20, "storm", 2),
    "big_mana": ("scaling_mana", 3, "large_body", 6),
    "spell_copy": ("spell", 16, "copy", 3),
    "disruption": ("quick_answer", 6, "counterspell", 4),
    "taxes": ("cheap", 12, "restriction", 4),
    "sacrifice": ("outlet", 3, "death_payoff", 3),
    "reanimation": ("loot", 6, "revive", 4),
    "self_mill": ("self_mill", 5, "return", 4),
    "repeatable_death": ("repeat", 2, "outlet", 3),
    "enter_triggers": ("creature", 16, "entry_payoff", 4),
    "extra_turns": ("draw", 8, "extra_turn", 2),
    "blink": ("blink", 4, "enters", 7),
    "lifegain": ("life", 7, "life_payoff", 3),
    "draw_payoffs": ("draw", 9, "draw_payoff", 3),
    "wheels": ("wheel", 3, "draw_payoff", 3),
    "direct_damage": ("burn", 9, "burn_payoff", 2),
    "graveyard_spells": ("spell", 15, "yard_engine", 1),
    "empty_library": ("empty_library", 1, "empty_win", 1),
    "poison": ("poison", 4, "counters", 3),
}
DENSITY = {
    "fast_combat": ("early_body", 21), "ramp": ("large_body", 14), "counters": ("counters", 14),
    "equipment": ("equipment", 12), "disruption": ("counterspell", 10), "taxes": ("restriction", 9),
    "token_engine": ("tokens", 20), "direct_damage": ("burn", 18), "mill": ("mill", 8),
    "tutors": ("find", 9), "reanimation": ("revive", 10), "blink": ("blink", 8),
    "poison": ("poison", 6), "exile": ("cards_exiled", 8), "untap": ("untap", 10),
    "alternative": ("alternate", 2), "walkers": ("planeswalker", 8), "copy": ("copy", 6),
    "enchantments": ("enchantment", 24), "artifacts": ("artifact", 28), "auras": ("aura", 8),
    "legends": ("legendary", 24), "sagas": ("saga", 7), "vehicles": ("vehicle", 6),
}


def identify(counts):
    """Return only mechanic weights, never cards, hidden zones or winning odds."""
    result = {}
    for name, (supply, a, payoff, b) in CONNECTIONS.items():
        result[name] = min(1., counts.get(supply, 0) / a) * min(1., counts.get(payoff, 0) / b)
    for name, (tag, count) in DENSITY.items():
        result[name] = max(result.get(name, 0.), min(1., counts.get(tag, 0) / count))
    return {name: round(value, 3) for name, value in result.items() if value > 0}


def plan_value(card_tags, plans, board_counts, held, *, defensive):
    """A bounded tie-breaker. Available partners carry more weight than a prior."""
    if not plans:
        return 0.
    best = secondary = 0.
    for name, strength in plans.items():
        pair, density = CONNECTIONS.get(name), DENSITY.get(name)
        score = 0.
        if density and density[0] in card_tags:
            score = strength
        if pair:
            supply, _, payoff, _ = pair
            if supply in card_tags:
                score = max(score, strength * (1. + 2 * min(1, board_counts[payoff])))
            if payoff in card_tags:
                ready = min(2, max(0, held[supply] - int(supply in card_tags)))
                score = max(score, strength * (2 + ready + min(2, board_counts[supply]) * .5))
        if score > best:
            best, secondary = score, best
        elif score > secondary:
            secondary = score
    amount = min(5., best + .35 * secondary)
    if defensive and not card_tags.intersection(("guard", "answer", "sweep", "protect", "counterspell")):
        amount *= .3
    return amount


def signals(card):
    return {s for row in card.get("forecast", {}).values() for s in row.get("plan_signals", ())}


def _known_line(board, ignored, description):
    """Estimate only a public win or setup on the stack, following counter chains in order."""
    gone, exile = {ignored}, set()
    for row, roles, ops in description:
        actor = row.get("ctl")
        if row["id"] in gone or actor not in board.players:
            continue
        if ops.keys() & COUNTERS:
            gone.update(row.get("targets", ()))
        if "empty_win" in roles and row.get("kind") in ("triggered_ability", "spell"):
            if actor in exile or board.players[actor].get("lib_n", 99) == 0:
                return 1 if actor == board.seat else -1
        if roles & {"name_exile", "repeated_exile"} and row.get("kind") == "spell":
            exile.add(actor)
    return 0


def counter_windows(board):
    """A public combo can matter to every opponent, including the uninvolved third seat."""
    if board.kind != "priority" or not 1 <= len(board.stack) <= 24:
        return
    rows = [(r, signals(board.cards[r["id"]]), visible_ops(board.cards[r["id"]])) for r in board.stack]
    if not any("empty_win" in roles for _, roles, _ in rows):
        return
    normal = _known_line(board, None, rows)
    for row, _, _ in rows:
        ref = row["id"]
        change = _known_line(board, ref, rows) - normal
        if change:
            counter_value(board, ref)
            board._counter_values[ref] = 900 * change
