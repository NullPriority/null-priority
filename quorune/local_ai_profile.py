"""Trusted, one-seat preparation of numeric game-plan signals from an unordered starting list."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from .local_ai_features import _read, enrich_observation
from .local_ai_forecast import visible_ops
from .local_ai_gameplan import identify, tags
from .local_ai_observation import _abilities, keywords, number
from .local_ai_scoring import COUNTERS, REMOVAL


def starting_list(deck):
    """Use only the submitted deck definition, never a game or a zone."""
    return {"commanders": sorted(deck.commanders), "main": sorted(
        (entry.name, entry.quantity) for entry in deck.entries if entry.board == "mainboard"
    )}


def _summary(record, semantics):
    effects, forecast = {}, {}
    for program in semantics.programs_for_oracle(record.oracle_id):
        _abilities(effects, program)
        if values := _read(program):
            forecast[program.ability_id] = values
    return dict(t=record.type_line, mv=record.mana_value, k=record.keywords, p=record.power,
                q=record.toughness, colors=record.colors, effects=effects, forecast=forecast)


def roles(card):
    """A card may supply several resources and also reward resources supplied by others."""
    types = set(card.get("t", "").lower().split())
    keys = keywords(card)
    ops = visible_ops(card)
    facts = card.get("forecast", {})
    provide = types.intersection({"land", "artifact", "enchantment", "creature", "instant", "planeswalker",
                                  "sorcery", "equipment", "aura", "legendary", "saga", "vehicle", "battle"})
    want = set()
    if "land" not in types:
        provide.add("spell")
        if "creature" not in types:
            provide.add("noncreature")
    friendly_tokens = ("create_token" in ops and not any(note.get("compensation") for note in facts.values()))
    if "creature" in types or friendly_tokens:
        provide.add("body")
        provide.update("key_" + k for k in keys if k in ("flying", "lifelink", "trample", "haste"))
    if friendly_tokens:
        provide.add("tokens")
    if keys.intersection({"flying", "trample", "menace", "double strike", "unblockable", "haste"}):
        provide.add("pressure")
    if keys.intersection({"lifelink"}) or "life" in ops or "drain_each_opponent" in ops:
        provide.add("life")
    if {"place_counters", "add_counter_selected", "fixed_self_counter_keyword_action"}.intersection(ops):
        provide.add("counters")
    if "double_counters_on_targets" in ops:
        want.add("counters")
    if "pump_controlled_creatures" in ops or any(
            "team" in n and (n.get("team_power") or n.get("team_maximum_power") or "minimum_power" in n)
            for n in facts.values()):
        want.add("body")
        want.add("tokens")
    if ("equipment" in types or "aura" in types) and "attach" in ops:
        want.add("body")
    if ops.keys() & ({"reanimate", "return_graveyard_card_to_owner_hand", "reanimate_targets"}):
        provide.add("recursion")
        want.add("graveyard")
    if ops.keys() & {"mill", "surveil", "discard"}:
        provide.add("graveyard")
    if "land" not in types and ("attached_mana" in ops or any(
            n.get("mana_source") or n.get("destination") == "battlefield" for n in facts.values())):
        provide.add("ramp")
    if "land" not in types and number(card.get("mv")) >= 5:
        want.add("ramp")
    if "draw" in ops or ops.keys() & {"scry", "fixed_library_selection"}:
        provide.add("selection")
    if (COUNTERS | REMOVAL).intersection(ops) and "creature" not in types:
        provide.add("interaction")
    if COUNTERS.intersection(ops):
        provide.add("counterspell")
    if ops.keys() & {"destroy_all", "_creature_sweep"}:
        provide.update(("sweep", "interaction"))
    if any(effect.get("_engine") and facts.get(key, {}).get("trigger") != "permanent.enter.self"
           for key, effect in card.get("effects", {}).items()):
        provide.add("engine")
    if (ops.keys() & {"create_damage_prevention_shield", "protection_from_everything_until_next_turn"}
            or any(note.get("can_protect") or note.get("granted") in ("hexproof", "protection", "indestructible")
                   or {"hexproof", "indestructible"}.intersection(note.get("team", ())) for note in facts.values())):
        provide.add("protection")
    if ("damage_each_opponent" in ops or any(row.get("targets_players") for row in facts.values())
            and {"damage", "lose_life"} & ops.keys()):
        provide.add("reach")
    for note in facts.values():
        if note.get("anthem"):
            want.add("body")
            if note["anthem"].get("token"):
                want.add("tokens")
            want.update("key_" + k for k in note["anthem"].get("keywords_all", ()))
        provide.update("key_" + k for k in note.get("token_keywords", ()))
        event = note.get("trigger")
        if event == "spell.cast" and note.get("own_cast"):
            want.update(note.get("cast_types") or ("noncreature" if note.get("noncreature") else "spell",))
        if event == "land.enter":
            want.update(("land", "ramp"))
        if event == "creature.enter":
            want.update(("body", "tokens"))
        if event == "creature.dies":
            want.update(("body", "tokens", "sacrifice"))
        if event == "life.gained":
            want.add("life")
        if event == "creature.attacks":
            want.add("pressure")
        if event == "damage.dealt":
            want.add("pressure")
        if note.get("sacrifices"):
            provide.add("sacrifice")
            want.add("tokens")
    return provide, want


def compile_profile(roster, card_db, semantics):
    """Count typed connections without keeping names, identifiers, order or zones.

    The commander increases the weight of its compatible roles because its
    initial availability is public. A deck still has to supply the other half.
    """
    if not roster:
        return {}
    main = Counter()
    for name, count in roster.get("main", ()):
        if isinstance(name, str) and type(count) is int and count > 0:
            main[name] += count
    commanders = set(roster.get("commanders", ()))
    supply, demand, curve, colors = Counter(), Counter(), Counter(), Counter()
    windows = {}
    mechanics = Counter()
    singleton_spells = True
    peak_cost = 0
    supported = 0
    for name in sorted(set(main) | commanders):
        try:
            record = card_db.lookup(name, fuzzy=False)
        except KeyError:
            continue
        card = _summary(record, semantics)
        provided, wanted = roles(card)
        copies = main[name]
        supported += copies
        for signal in tags(card):
            mechanics[signal] += copies + 3 * (name in commanders)
        if "land" not in provided and copies > 1:
            singleton_spells = False
        if "land" not in provided and copies:
            peak_cost = max(peak_cost, number(card["mv"]))
            curve[min(9, max(0, number(card["mv"])))] += copies
            for color in card["colors"]:
                colors[color] += copies
        for tag in provided:
            supply[tag] += copies + 2 * (name in commanders)
            if copies:
                slots = windows.setdefault(tag, [0] * 10)
                slots[min(9, max(0, number(card.get("mv"))))] += copies
        for tag in wanted:
            demand[tag] += copies + 3 * (name in commanders)
    if supported == 0:
        return {}
    playable = max(1, sum(curve.values()))
    target = next((v for v in range(10) if sum(curve[j] for j in range(v + 1)) >= playable * .70), 5)
    links = {key: round(min(1., supply[key] / 10) * min(1., demand[key] / 4), 3)
             for key in sorted(supply.keys() & demand.keys()) if supply[key] and demand[key]}
    resolved = supported > 0 and supported == sum(main.values())
    return dict(version=2, plans=identify(mechanics), spell_singletons=singleton_spells and resolved,
                all_singletons=resolved and max(main.values(), default=0) == 1,
                separate_commanders=resolved and bool(commanders) and not commanders.intersection(main),
                maximum_cost=peak_cost if resolved else None,
                cards_by_role=dict(sorted(mechanics.items())), size=supported,
                curve=[curve[j] for j in range(10)], target_mana=max(3, target),
                supply=dict(sorted(supply.items())), demand=dict(sorted(demand.items())),
                colors=dict(sorted(colors.items())), links=links,
                windows={k: tuple(windows[k]) for k in sorted(windows)})


def _detached(profile):
    return {k: v.copy() if isinstance(v, (dict, list)) else v for k, v in profile.items()}


def profiled_enricher(card_db, semantics, starting_list):
    """One instance per match, kept on the trusted side of the pilot boundary.

    The lookup key comes from the authenticated packet's principal, never the
    decision actor or active player. Only detached aggregate facts cross over.
    """
    profiles = {}

    def attach(observation):
        observation.pop("deck_profile", None)
        enrich_observation(observation, card_db, semantics)
        principal = observation.get("principal", "")
        state = observation.get("state") or {}
        seat = principal.removeprefix("pilot:")
        if not principal.startswith("pilot:") or not seat or seat not in state.get("players", {}):
            return
        game = (state.get("game") or {}).get("id")
        key = game, seat
        if key not in profiles:
            roster = starting_list(seat)
            profiles[key] = compile_profile(roster, card_db, semantics) if isinstance(roster, Mapping) else {}
        if profiles[key]:
            observation["deck_profile"] = _detached(profiles[key])
    return attach
