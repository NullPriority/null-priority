"""Additional public quantities for forecasts. No database access inside the pilot."""
from __future__ import annotations

from collections.abc import Mapping

from .local_ai_resources import resource_view
from .local_ai_roles import record_window
from .local_ai_event_links import event_links
from .local_ai_gameplan import counter_windows, program_signals
from .local_ai_disruption import entry_answer
from .local_ai_discounts import after_instant_or_sorcery
from .local_ai_observation import SeatHistory, enrich_observation as _base_enrich
from .rules.effect_shape_walkers import nested_effects


def _cast_filter(condition):
    """Keep only positive type filters and the common noncreature trigger."""
    out = {}
    if not isinstance(condition, Mapping):
        return out
    for clause in condition.get("all", (condition,)):
        field, op, value = clause.get("field"), clause.get("op"), clause.get("value")
        if field == "controller" and value == "$source.controller" and op in ("eq", "ne"):
            out["own_cast" if op == "eq" else "opponent_cast"] = True
        if field in ("types", "subtypes", "supertypes") and op == "contains_any" and isinstance(value, list):
            out["cast_types"] = tuple(value)
        negative = clause.get("not") or {}
        if negative.get("field") == "types" and negative.get("value") == ["creature"]:
            out["noncreature"] = True
        options = clause.get("any") or ()
        if options and all(c.get("op") == "contains_any" and c.get("field") in ("types", "subtypes", "supertypes")
                           and isinstance(c.get("value"), list) for c in options):
            out["cast_types"] = tuple(t for c in options for t in c["value"])
    return out


def _permanent(handler, out):
    kind = handler.get("handler_id")
    if (kind == "damage.prevention.prohibition.v1"
            and (handler.get("rule") or {}).get("scope") == "controller_creatures_combat"):
        out["unpreventable_combat"] = True
    if kind in ("replacement.damage.quantity.v1", "replacement.damage.quantity.v2"):
        condition = handler.get("condition") or {}
        mod = handler.get("modification") or {}
        if (condition.get("source_controller_relation") in ("any", "source_controller")
                and condition.get("target_controller_relation") == "opponent"
                and not any(condition.get(key) for key in ("target_kinds", "target_types_all",
                                                             "source_types_all", "source_types_any", "exclude_source_ref"))
                and type(mod.get("multiplier")) is int and mod["multiplier"] > 0
                and type(mod.get("additional")) is int and mod["additional"] >= 0):
            out.update(damage_multiplier=mod["multiplier"], damage_extra=mod["additional"],
                       damage_colors=tuple(condition.get("source_colors_all", ())),
                       combat_only=condition.get("combat"))
    if (kind == "prevention.damage.half_rounded_up.v1"
            and handler.get("condition") == {"recipient": "controller_or_controlled_permanent"}
            and handler.get("modification") == {"amount": "half", "rounding": "up"}):
        out["prevent_half"] = True
    if kind == "ability.static.trigger-prohibition.v2":
        value = (handler.get("fragment") or {}).get("value") or {}
        if value.get("rule") == "prevent_creature_enters" and not value.get("subtype"):
            out["silences_entry"] = True
        if value.get("rule") == "prevent_creature_enters_dies" and not value.get("subtype"):
            out["silences_creature_events"] = True
    if kind == "modification.cast-cost.fixed-query.v1":
        modifier = handler.get("modifier") or {}
        queries = modifier.get("predicates_any") or ()
        delta = modifier.get("mana_adjustment") or {}
        if (modifier.get("affected_controller") in ("all_players", "source_controller", "opponents")
                and modifier.get("ordinal") == "any" and modifier.get("turn_relation") == "any"
                and not any(modifier.get(k) for k in ("cast_origin_zones", "excluded_cast_origin_zones",
                                                       "multiplier", "minimum_mana_value", "maximum_mana_value"))
                and type(delta.get("GENERIC")) is int and len(queries) == 1
                and queries[0].get("excluded_types") == ["creature"]
                and not any(v for k, v in queries[0].items() if k != "excluded_types")):
            out["noncreature_cost"] = delta["GENERIC"]
            out["cost_relation"] = modifier["affected_controller"]
    if kind == "replacement.zone.entry-state.v1" and handler.get("source_relation") == "affected_object":
        condition = handler.get("condition") or {}
        instruction = handler.get("instruction") or {}
        if instruction.get("tapped"):
            out["enters_tapped"] = True
            out["check_types"] = tuple(condition.get("controlled_basic_types_any", ()))
            out["minimum_opponents"] = condition.get("minimum_opponents")
    if kind == "replacement.zone.dynamic-self-entry-counter.v1" and handler.get("counter_name") == "+1/+1":
        amount = handler.get("amount_spec") or {}
        if amount.get("value_source") == "cast_x" and amount.get("calculation") == "multiply":
            out["x_counters"] = amount.get("coefficient", 1)
            out["counter_offset"] = amount.get("offset", 0)
    if (kind == "replacement.zone.self-entry-counter.v1" and handler.get("counter_name") == "+1/+1"
            and not handler.get("optional") and type(handler.get("amount")) is int):
        out["entry_counters"] = handler["amount"]
    if kind == "replacement.zone.external-entry-counter.v1":
        clause = handler.get("entry_counter") or {}
        if (clause.get("amount_source") == "source_power" and not clause.get("required_subtype")
                and not clause.get("excluded_subtype")):
            out["entry_power"] = True
    ability = handler.get("ability") or {}
    if ability.get("mana_ability"):
        out["mana_source"] = True
        if not any((ability.get("mana") or {}).values()) and not ability.get("sacrifice_source"):
            bundles = ability.get("fixed_mana_outputs") or ()
            colors = {color for mode in bundles for color, n in (mode.get("bundle") or {}).items()
                      if color in tuple("WUBRGC") and type(n) is int and n > 0}
            if colors and not ability.get("dynamic_mana_output"):
                out["mana_colors"] = tuple(sorted(colors))
            if (ability.get("color_set_mana_output") or {}).get("relation") == "commander_identity":
                out["mana_identity"] = True
    mana = ability.get("dynamic_mana_output") or ability.get("output") or {}
    if isinstance(mana, Mapping) and mana.get("kind") == "source_chosen_color_mana":
        out["designated_mana"] = True
        out["fixed_colors"] = tuple(k for k, count in (mana.get("fixed_alternative") or {}).items()
                                     if count and k in tuple("WUBRGC"))
    if ability.get("sacrifice_source") or any(
        isinstance(cost, Mapping) and cost.get("k") == "sacrifice_one"
        for cost in ability.get("choose_cost", ()) or ()
    ):
        out["sacrifices"] = True
    if ability.get("builtin_semantic_key") == "builtin:equip":
        payment = ability.get("mana") or {}
        out["equip"] = sum(n for n in payment.values() if type(n) is int)
        out["equip_generic"] = payment.get("GENERIC", 0)
    if handler.get("handler_id") == "modification.activation-cost.fixed-generic.v1":
        cost = handler.get("modifier") or {}
        if (cost.get("ability_scope") == "equip" and cost.get("controller_relation") == "source_controller"
                and cost.get("subject_relation") == "any" and not any((cost.get("predicate") or {}).values())
                and type(cost.get("generic_adjustment")) is int):
            out["equip_adjustment"] = cost["generic_adjustment"]
    if handler.get("handler_id") == "continuous.anthem.fixed-query.v2":
        condition = handler["condition"]
        query = condition.get("predicate") or {}
        stats = handler.get("modifier") or {}
        state_filter = query.get("state_predicate") or {}
        if (state_filter.get("equipped") is True
                and not any(v for k, v in state_filter.items() if k != "equipped")
                and not any(v for k, v in query.items() if k not in ("state_predicate", "types_all", "zones"))
                and query.get("types_all") == ["creature"] and condition.get("target_controller") == "source_controller"):
            out["equipped_power"] = stats.get("power", 0)
            out["equipped_health"] = stats.get("toughness", 0)
        accepted = {"types_all", "subtypes_all", "keywords_all", "colors_all", "token", "zones"}
        if (condition.get("target_controller") in ("source_controller", "any")
                and not any(v for k, v in query.items() if k not in accepted)
                and stats.get("power") and type(stats["power"]) is int):
            out["anthem"] = {key: query.get(key) for key in sorted(accepted - {"zones"}) if query.get(key) is not None}
            out["universal"] = condition.get("target_controller") == "any"
            out["anthem_power"] = stats["power"]
            out["anthem_health"] = stats.get("toughness", 0)
    if handler.get("handler_id") != "continuous.attached.fixed-characteristics.v1":
        return
    modifier = handler.get("modifier") or {}
    for key in ("power", "toughness"):
        amount = modifier.get(key)
        if type(amount) is int and amount != 0:
            out["add_" + key] = amount
    if modifier.get("add_abilities"):
        out["adds"] = tuple(k.lower() for k in modifier["add_abilities"] if isinstance(k, str))
    size = modifier.get("quantity") or {}
    query = size.get("query") if isinstance(size, Mapping) else None
    if (query and size.get("scope") == "controller_zone" and query.get("types_all") == ["land"]
            and query.get("zones") == ["battlefield"] and type(modifier.get("quantity_power")) is int):
        out["per_land"] = modifier["quantity_power"]
    if (query and size.get("scope") == "controller_zone" and query.get("types_any")
            and query.get("zones") == ["battlefield"]
            and not any(v for k, v in query.items() if k not in ("types_any", "zones"))):
        out["per_types"] = tuple(query["types_any"])
        out["type_power"] = modifier.get("quantity_power", 0)
        out["type_health"] = modifier.get("quantity_toughness", 0)


def _scalars(effects):
    info = {}
    for effect in nested_effects(effects):
        op = effect["op"]
        record_window(effect, info)
        amount = effect.get("amount", effect.get("delta"))
        if isinstance(amount, Mapping):
            origin = amount.get("origin")
            if op == "damage":
                if amount.get("kind") == "cast_x_effect_amount":
                    info["damage_x"] = amount.get("coefficient", 1)
                if origin == "paid_sacrifice_creature_stat" and amount.get("characteristic") == "power":
                    info["damage_sacrifice"] = amount.get("coefficient", 1)
            if op == "lose_life" and origin == "target_graveyard_mana_value" and effect.get("player") == "$controller":
                info["pay_mana_value"] = amount.get("coefficient", 1)
            if (op == "life" and effect.get("player") == "$controller" and origin in (
                    "paid_sacrifice_creature_stat", "paid_activation_creature_stat")
                    and amount.get("characteristic") in ("power", "toughness")):
                info["paid_life_stat"] = amount["characteristic"]
                info["paid_life_factor"] = amount.get("coefficient", 1)
            if op == "life" and origin == "target_characteristic" and amount.get("characteristic") == "power":
                player = effect.get("player")
                if isinstance(player, Mapping) and player.get("kind") == "target_controller_information":
                    info["life_to_target_controller"] = amount.get("coefficient", 1)
        if (op == "damage" and effect.get("target") == "$context.defender"
                and effect.get("declared_attacker_recipient_damage") and type(amount) is int):
            info["damage_per_attack"] = amount
        if op == "mana" and effect.get("player") == "$controller" and effect.get("color") in tuple("WUBRGC"):
            if type(amount) is int:
                info["produce"] = effect["color"]
                info["quantity"] = amount
        if op == "life" and type(amount) is int and effect.get("player") == "$controller":
            info["controller_life"] = amount
        if op == "lose_life" and type(amount) is int:
            if effect.get("player") == "$context.player":
                info["drain_caster"] = amount
            if effect.get("player") == "$controller":
                info["life_payment"] = amount
        if op == "modify_all_matching_permanents_until_end_of_turn":
            if (effect.get("predicate") or {}).get("controller") == "$controller":
                info["team"] = tuple(k.lower() for k in effect.get("keywords", ()) if isinstance(k, str))
                if type(effect.get("power")) is int:
                    info["team_power"] = effect["power"]
                if type(effect.get("toughness")) is int:
                    info["team_toughness"] = effect["toughness"]
                predicate = effect["predicate"]
                if predicate.get("colors_all"):
                    info["team_colors"] = tuple(predicate["colors_all"])
                if effect.get("white_creature_protection_color"):
                    info["team_protection"] = True
                power = effect.get("power")
                if isinstance(power, Mapping) and power.get("origin") == "public_characteristic_aggregate":
                    aggregate = power.get("aggregate") or {}
                    if (aggregate.get("characteristic") == "power" and aggregate.get("reduction") == "maximum"
                            and aggregate.get("controller_relation") == "source_controller"):
                        info["team_maximum_power"] = True
                allowed = {"zones", "controller", "types_all", "numeric_characteristic"}
                limit = predicate.get("numeric_characteristic") or {}
                if (not any(v for k, v in predicate.items() if k not in allowed)
                        and predicate.get("types_all") == ["creature"]
                        and (not limit or (limit.get("characteristic") == "power"
                             and limit.get("comparison") == "at_least" and type(limit.get("value")) is int))):
                    info["minimum_power"] = limit.get("value", 0)
        if op == "counter_unless_pay" and isinstance(effect.get("cost"), Mapping):
            info["tax"] = sum(v for v in effect["cost"].values() if type(v) is int)
        if op == "creature_power_damage" and effect.get("kind") == "target_power_creatures_and_opponents":
            info["power_sweep"] = True
        if op == "damage_fixed_set" and effect.get("announced_allocation"):
            info["divided"] = True
        if op == "destroy_all":
            query = (effect.get("set") or {}).get("query") or {}
            if query.get("types_all") == ["creature"] or query.get("types_any") == ["creature"]:
                info["destroy_creatures"] = True
                spec = effect["set"]
                # A tapped-only, mana-value-limited or otherwise filtered set cannot
                # be credited with removing every attacker in a forecast.
                if (spec.get("controller_relation") not in ("any", "opponents")
                        or spec.get("exclude_source") or spec.get("target_controller")
                        or set(spec) - {"controller_relation", "target_controller", "exclude_source", "query"}
                        or query.get("zones") != ["battlefield"]
                        or any(query.get(k) not in (None, [], ["creature"]) for k in ("types_any", "types_all"))
                        or any(v is not None and v != [] and not (k == "include_phased_out" and v is False)
                               for k, v in query.items() if k not in ("zones", "types_all", "types_any"))):
                    info["limited_destruction"] = True
        if (op == "create_token" and isinstance(effect.get("controller"), Mapping)
                and effect["controller"].get("kind") == "target_controller_information"):
            token = effect.get("characteristics") or {}
            if str(token.get("power", "")).isdigit() and str(token.get("toughness", "")).isdigit():
                info["compensation"] = (int(token["power"]), int(token["toughness"]))
        if op == "create_token" and effect.get("controller") == "$controller":
            token = effect.get("characteristics") or {}
            if "Creature" in token.get("type_line", "") and type(effect.get("quantity")) is int:
                info["tokens"] = effect["quantity"]
                info["token_colors"] = tuple(token.get("colors", ()))
                info["token_types"] = tuple(token["type_line"].lower().split())
                for key in ("power", "toughness"):
                    if str(token.get(key, "")).isdigit():
                        info["token_" + key] = int(token[key])
                info["token_keywords"] = tuple(str(v).lower() for v in token.get("keywords", ()))
        if op == "apply_source_characteristics_until_end_of_turn" and effect.get("remove_keywords"):
            info["removed"] = tuple(k.lower() for k in effect["remove_keywords"] if isinstance(k, str))
        if op == "exile_public_graveyard_card_result":
            result = effect.get("result") or {}
            counter = result.get("source_counter") or {}
            if result.get("card_type") in ("creature", "permanent") and (
                    counter.get("counter") == "+1/+1" or result.get("life_gain")):
                info["reward_for"] = result["card_type"]
        if op == "grant_declaration_restriction_until_end_of_turn":
            value = effect.get("restriction")
            if isinstance(value, str):
                info["restriction"] = value
            elif (isinstance(value, Mapping) and value.get("kind") == "keyword"
                  and value.get("except_matching") and isinstance(value.get("quality"), str)
                  and effect.get("card") == "$source.zone_object"):
                info["blockers_require"] = value["quality"].lower()
        if op == "move" and effect.get("destination") in ("library", "exile", "hand"):
            info["move_to"] = effect["destination"]
        if op == "draw" and effect.get("player") == "$target.0":
            info["target_draws"] = True
        if op == "choose_option" and "then_by_choice" in effect:
            colors = []
            for color, effects_for_color in effect["then_by_choice"].items():
                if color in (*"WUBRG", "colorless") and any(
                    e.get("op") == "grant_keyword_until_end_of_turn"
                    and str(e.get("keyword", "")).lower() == "protection" for e in effects_for_color
                ):
                    colors.append(color)
            if colors:
                info["protection_colors"] = tuple(colors)
        if op == "grant_keyword_until_end_of_turn":
            info["granted"] = str(effect.get("keyword", "")).lower()
        if op == "modify_stats_until_end_of_turn" and type(effect.get("toughness")) is int:
            info["toughness"] = effect["toughness"]
        if op == "put_card_from_hand" and effect.get("player") == "$controller":
            query = effect.get("query") or {}
            required = (*query.get("types_all", ()), *query.get("subtypes_all", ()))
            if required and not any(v for k, v in query.items() if k not in ("types_all", "subtypes_all", "zones")):
                info["deploy"] = tuple(required)
        if op == "search" and effect.get("destination") in ("hand", "battlefield"):
            info["destination"] = effect["destination"]
    return info


def _read(program):
    data = _scalars(program.effects)
    event_links(program, data)
    if answer := entry_answer(program):
        data["entry_answer"] = answer
    if signals := program_signals(program):
        data["plan_signals"] = signals
    schema = program.target_schema or {}
    modes = schema.get("modes")
    categories = schema.get("categories", ())
    if categories:
        data["targets_players"] = "player" in categories
    for handler in program.handlers:
        _permanent(handler, data)
    condition = getattr(program, "event_condition", None) or {}
    if program.event == "spell.cast":
        data.update(_cast_filter(condition))
    if (program.event == "creature.attacks" and condition.get("field") == "card"
            and condition.get("op") == "eq" and condition.get("value") == "$source.ref"
            and "minimum_power" in data):
        data["self_attack"] = True
    if (program.event == "creature.dies" and condition.get("field") == "attachments"
            and condition.get("op") == "contains_any" and condition.get("value") == ["$source.ref"]):
        data["attached_death"] = True
    if program.event == "permanent.enter.self":
        fact = condition.get("condition") or {}
        if fact.get("fact") == "opponent_has_greater_metric" and fact.get("fact_parameter") == "land_count":
            data["catch_up"] = True
    for clause in condition.get("all", (condition,)):
        if clause.get("field") in ("controller", "player") and clause.get("op") == "eq":
            data["controller_event"] = clause.get("value") == "$source.controller"
        if (clause.get("field") == "attacker_characteristics_power" and clause.get("op") == "lte"
                and type(clause.get("value")) is int):
            data["maximum_attacker_power"] = clause["value"]
        if clause.get("field") == "card" and clause.get("value") == "$source.ref":
            data["self_only"] = clause.get("op") == "eq"
    if program.event == "activate" and data.get("granted") in ("protection", "hexproof", "indestructible"):
        data["can_protect"] = True
        data["other_only"] = bool(schema.get("source_excluded") or schema.get("source_exclusion"))
        data["tap_required"] = any((h.get("ability") or {}).get("tap_source") for h in program.handlers)
    if program.event == "permanent.enter.self" and any(e.get("op") == "attach" for e in program.effects):
        data["free_attach"] = True
    if isinstance(modes, Mapping):
        data["modes"] = {m: _scalars(v.get("effects", ())) for m, v in modes.items() if isinstance(v, Mapping)}
    if program.event == "cast.cost.modify" and (discount := after_instant_or_sorcery(program)):
        data["after_instant_sorcery"] = discount
    if program.active_zone == "battlefield" and program.event not in ("activate", "resolve"):
        data["trigger"] = program.event
    return data


def enrich_observation(observation, card_db, semantics):
    """Observe exactly the successful, identity-checked lookups made by the original adapter."""
    annotations = {}

    class Reader:
        @staticmethod
        def programs_for_oracle(oracle_id):
            definition = annotations.setdefault(oracle_id[:8], {})
            for program in semantics.programs_for_oracle(oracle_id):
                if facts := _read(program):
                    definition[program.ability_id] = facts
                yield program

    _base_enrich(observation, card_db, Reader)
    for row in observation.get("defs", ()):
        if row.get("effects") and row.get("cid") in annotations:
            row["forecast"] = annotations[row["cid"]]


class ForecastHistory(SeatHistory):
    """Keep the small numeric supplement for this principal, including on incremental views."""

    def read(self, observation, decision, enhanced):
        previous = self.identity, self.turn
        board = super().read(observation, decision, enhanced)
        if previous != (self.identity, self.turn):
            self.cover = {}
            self.protected = {}
        if observation.get("retry"):
            self.protected = {}
        if previous[0] != self.identity or observation.get("retry"):
            self.commitment = None
            self.sequence = None
        if previous[0] != self.identity:
            self.life = {}
            self.gained = {}
        decay = .75 ** max(0, self.turn - previous[1])
        for seat, player in board.players.items():
            current = player["life"]
            delta = current - self.life.get(seat, current)
            self.gained[seat] = min(30., decay * self.gained.get(seat, 0.) + max(0, delta))
            self.life[seat] = current
        board.gained = self.gained.copy()
        board.profile = (observation.get("deck_profile") or {}) if observation.get("principal") == f"pilot:{board.seat}" else {}
        board.castable = {a.get("card") for a in decision["legal_actions"] if a.get("action") == "cast"}
        board.can_play_land = any(a.get("action") == "play_land" for a in decision["legal_actions"])
        # Some spells come from a revealed library card. Index only the
        # current seat's explicitly projected, face-up, offered references.
        if observation.get("principal") == f"pilot:{board.seat}":
            granted = {a.get("card") for a in decision["legal_actions"]
                       if a.get("from") == "library" and a.get("action") in ("cast", "play_land")}
            for card in board.me.get("known_top", ()):
                ref = card.get("id")
                if ref and ref in granted and ref not in board.cards and not card.get("fd"):
                    board._add(card, board.seat, self, "library")
        board.commitment = None
        board.follow_up = None
        if self.sequence and observation.get("principal") == f"pilot:{board.seat}":
            engine, partner, deadline = self.sequence
            settled = any(c["id"] == engine for c in board.boards[board.seat])
            waiting = any(c["id"] == partner for c in board.hand)
            if self.turn > deadline or not waiting or not settled and not board.stack:
                self.sequence = None
            elif settled:
                board.follow_up = engine, partner
        if self.commitment and observation.get("principal") == f"pilot:{board.seat}":
            cid, due = self.commitment
            available = next((c for c in board.hand if c.get("cid") == cid), None)
            present = next((c for c in board.boards[board.seat] if c.get("cid") == cid), None)
            if self.turn > due or (present and ("Equipment" not in present.get("t", "") or present.get("at"))):
                self.commitment = None
            elif available or present:
                board.commitment = cid
        for card in board.cards.values():
            definition = self.definitions.get(card.get("cid"), {})
            if definition.get("k"):
                card["printed_keywords"] = tuple(k.lower() for k in definition["k"])
        if observation.get("principal") == f"pilot:{board.seat}":
            resource_view(self, board, previous[0] != self.identity or not hasattr(self, "chosen_colors"),
                          bool(observation.get("retry")))
        counter_windows(board)
        if board.kind == "priority" and board.turn.get("step") == "beginning_combat":
            self.cover = _available_protection(board, decision)
        board.cover = getattr(self, "cover", {})
        board.shield_colors = {r: color for r, color in getattr(self, "protected", {}).items()
                               if r in board.cards and "protection" in {
                                   k.lower() for k in board.cards[r].get("k", ()) if isinstance(k, str)}}
        return board


def _available_protection(board, decision):
    """Remember a free protective activation offered just before combat, never its capability."""
    available = {}
    if board.stack or board.turn.get("active") != board.seat:
        return available
    for action in decision["legal_actions"]:
        ref = action.get("source")
        if action.get("action") != "activate" or ref not in board.cards:
            continue
        info = description(board.cards[ref], action.get("ability"))
        colors = info.get("protection_colors")
        price = action.get("cost_summary") or {}
        groups = (action.get("target_schema") or {}).get("groups") or ()
        if (not colors or len(groups) != 1 or set(price) - {"tap", "m"}
                or any((price.get("m") or {}).values())):
            continue
        available[ref] = frozenset(groups[0].get("legal_refs", ())), frozenset(colors)
    return available


def description(card, ability=None, modes=()):
    catalogue = card.get("forecast", {})
    if ability:
        return catalogue.get(ability) or catalogue.get("ability:" + ability, {})
    base = catalogue.get("spell:front", {})
    if not modes:
        return base
    result = {}
    for mode in modes:
        result.update(base.get("modes", {}).get(mode.partition("_repeat_")[0], {}))
    return result
