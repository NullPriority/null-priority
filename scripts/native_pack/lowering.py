"""Lower the supported subset of trusted V2 descriptors into the native pack wire."""

import re

from quorune.basic_land_types import BASIC_LAND_MANA
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.direct_target import permanent_target_schema
from quorune.object_predicate import ObjectQuerySpec
from quorune.util import mana_cost_to_vector


COLORS = dict(zip("WUBRGC", ("white", "blue", "black", "red", "green", "colorless"), strict=True))
CARD_TYPES = frozenset(("land", "creature", "artifact", "enchantment", "instant", "sorcery"))
KEYWORDS = {
    "flying": "flying", "reach": "reach", "vigilance": "vigilance", "haste": "haste", "defender": "defender",
    "first strike": "first_strike", "double strike": "double_strike", "trample": "trample",
    "deathtouch": "deathtouch", "lifelink": "lifelink", "menace": "menace", "hexproof": "hexproof",
    "indestructible": "indestructible",
}
ANY_TARGET = {"zones": ["player", "battlefield"], "categories": ["player", "permanent"],
              "predicate": "damageable", "count": 1}
ONE_CREATURE = permanent_target_schema(types_any=("creature",))
ONE_PLAYER = {"zones": ["player"], "categories": ["player"], "count": 1}
NO_MANA = dict.fromkeys(("GENERIC", *COLORS), 0)


class PackError(ValueError):
    """A required part of the native card/deck pack is unavailable."""


def _keys(value, keys):
    return isinstance(value, dict) and set(value) == set(keys)


def _fixed_int(value):
    return type(value) is int and -(2**31) <= value < 2**31


def _positive(value):
    return _fixed_int(value) and value > 0


def _is_unchanged_defaults(provided, expected):
    return _keys(provided, expected) and provided == expected


def _targets(schema):
    if schema is None:
        return []
    for value, target in ((ANY_TARGET, "any_target"), (ONE_CREATURE, "creature"), (ONE_PLAYER, "player")):
        if schema == value:
            return [target]
    raise PackError(f"unsupported target schema fields {sorted(schema) if isinstance(schema, dict) else type(schema).__name__}")


def _lower_effect(node, targets):
    op = node.get("op")
    if op == "damage" and _keys(node, ("op", "source", "target", "amount")):
        if node["source"] == "$source" and node["target"] == "$target.0" and targets and _positive(node["amount"]):
            return {"op": "damage", "amount": node["amount"], "target": 0}
    if op == "draw" and _keys(node, ("op", "player", "count", "private")):
        if node["player"] == "$controller" and node["private"] is True and not targets and _positive(node["count"]):
            return {"op": "draw", "amount": node["count"]}
    if op in ("bounce", "destroy", "exile") and _keys(node, ("op", "card")):
        if node["card"] == "$target.0" and targets == ["creature"]:
            return {"op": "return_to_hand" if op == "bounce" else op, "target": 0}
    if op == "modify_stats_until_end_of_turn" and _keys(node, ("op", "card", "power", "toughness")):
        if (node["card"] == "$target.0" and targets == ["creature"]
                and _fixed_int(node["power"]) and _fixed_int(node["toughness"])
                and (node["power"] or node["toughness"])):
            return {"op": "targeted_temporary_modifier", "target": 0, "power": node["power"],
                    "toughness": node["toughness"], "keywords": []}
    raise PackError(f"unsupported effect operation/shape {op!r}")


def _ability_wire(key, kind, *, targets=None, instructions=None):
    return {"id": key, "kind": kind, "targets": targets or [], "instructions": instructions or []}


def _simple_shell(ability, *, target_free=True, handlers=False, costs=False):
    if ((target_free and ability.target_schema is not None) or (not handlers and ability.handlers)
            or (not costs and ability.cost_schema is not None) or ability.event_condition is not None
            or ability.trigger_limit is not None):
        raise PackError("unsupported condition, cost, target, limit or runtime handler")


def _lower_intrinsic_mana(ability, subtypes):
    fields = ability.event_condition or {}
    form = fields.get("card_form_rule", {})
    subtype = form.get("basic_land_type")
    symbol = BASIC_LAND_MANA.get(subtype)
    expected = {"kind": "intrinsic_basic_land_mana", "schema_version": 1, "basic_land_type": subtype,
                "mana_symbol": symbol, "rule_id": "305.6"}
    if (ability.active_zone != "all" or ability.effects or ability.handlers or ability.destination is not None
            or ability.target_schema is not None or ability.cost_schema is not None or ability.trigger_limit is not None
            or symbol is None or subtype not in subtypes or fields != {"card_form_rule": expected}
            or ability.provenance.get("card_form_descriptor") != expected
            or "mana.intrinsic.basic_land_type" not in ability.capability_dependencies):
        raise PackError("unsupported or unbound intrinsic mana form")
    return _ability_wire(ability.key, {"kind": "mana", "output": COLORS[symbol]})


_TAP_COST = {
    "text": "{T}", "mana": NO_MANA, "complex_symbols": [], "tap_source": True, "untap_source": False,
    "discard_source": False, "sacrifice_source": False, "exile_source": False, "life_payment": 0,
    "energy_payment": 0, "loyalty_delta": None, "source_counter_removal_cost": None,
    "choices": [], "uncompiled_costs": [],
}


def _lower_activated_mana(ability):
    _simple_shell(ability, handlers=True, costs=True)
    if (ability.active_zone != "battlefield" or ability.effects or ability.destination is not None
            or len(ability.handlers) != 2 or not _is_unchanged_defaults(ability.cost_schema, _TAP_COST)):
        raise PackError("only the canonical tap-only fixed mana cost is supported")
    mana, catalog = ability.handlers
    body = mana.get("ability", {})
    slot = catalog.get("ability", {})
    modes = body.get("modes")
    if type(modes) is not list or len(modes) != 1 or not _keys(modes[0], ("bundle",)):
        raise PackError("only a fixed single mana output mode is supported")
    bundle = modes[0]["bundle"]
    if not _keys(bundle, COLORS) or any(type(quantity) is not int or quantity < 0 for quantity in bundle.values()):
        raise PackError("malformed fixed mana output")
    outputs = [color for color, amount in bundle.items() if amount == 1]
    if len(outputs) != 1 or sum(bundle.values()) != 1:
        raise PackError("only one unit of one fixed mana color is supported")
    shared_fields = {key: body.get(key) for key in ("ability_id", "line_index", "oracle_line", "cost_text", "effect_text")}
    expected_mana = {
        "handler_id": "ability.activated.mana.fixed-output.v1", "schema_version": 1, "event": "activate",
        "ability": {**shared_fields, "mana_cost": NO_MANA, "tap_source": True, "sacrifice_source": False,
                    "life_payment": 0, "modes": modes},
    }
    expected_catalog = {
        "handler_id": "activation.catalog.pinned.v1", "schema_version": 1, "event": "activate",
        "ability": {**shared_fields, "schema_version": 1, "zones": ["battlefield"], "mana": NO_MANA,
                    "complex_symbols": [], "tap_source": True, "untap_source": False, "discard_source": False,
                    "sacrifice_source": False, "exile_source": False, "life_payment": 0, "energy_payment": 0,
                    "loyalty_delta": None, "choices": [], "uncompiled_costs": [], "mana_ability": True,
                    "sorcery_speed": False, "generic_reduction_per_legendary_creature": 0,
                    "builtin_semantic_key": ability.key, "target_schema": None, "crew_threshold": None,
                    "fixed_mana_outputs": modes, "color_set_mana_output": None, "activation_limit": None,
                    "library_search_types": [], "activation_conditions": [], "dynamic_mana_output": None,
                    "mana_spend_restriction": None},
    }
    if (mana != expected_mana or catalog != expected_catalog or not slot.get("ability_id")
            or not _fixed_int(slot.get("line_index")) or slot["line_index"] < 0
            or ability.ability_id != f"ability:{slot['ability_id']}"
            or shared_fields["cost_text"] != "{T}"
            or any(not isinstance(shared_fields[key], str) for key in ("effect_text", "oracle_line"))
            or "mana.activated.fixed_output" not in ability.capability_dependencies):
        raise PackError("mana effect and activation catalog must encode the same unrestricted fixed tap ability")
    return _ability_wire(ability.key, {"kind": "mana", "output": COLORS[outputs[0]]})


def _lower_static(ability):
    _simple_shell(ability, handlers=True)
    if (ability.active_zone != "battlefield" or ability.effects or ability.destination is not None
            or len(ability.handlers) != 1 or "continuous.power_toughness.fixed_anthem" not in ability.capability_dependencies):
        raise PackError("unsupported static handler or scope")
    handler = ability.handlers[0]
    condition = handler.get("condition", {})
    modifier = handler.get("modifier", {})
    if (not _keys(handler, ("handler_id", "schema_version", "event", "condition", "modifier"))
            or handler["handler_id"] != "continuous.anthem.fixed-query.v2"
            or handler["schema_version"] != 2 or handler["event"] != "characteristics.evaluate"
            or not _keys(condition, ("target_controller", "predicate", "exclude_source"))
            or condition["predicate"] != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()
            or type(condition["exclude_source"]) is not bool
            or not _keys(modifier, ("power", "toughness")) or not all(_fixed_int(x) for x in modifier.values())
            or not any(modifier.values())):
        raise PackError("unsupported continuous characteristic handler envelope")
    if condition["target_controller"] == "source_controller":
        selector = "other_controlled_creatures" if condition["exclude_source"] else "controlled_creatures"
    elif condition["target_controller"] == "any" and condition["exclude_source"] is False:
        selector = "all_creatures"
    else:
        raise PackError("unsupported continuous recipient scope")
    return _ability_wire(ability.key, {"kind": "static"}), {
        "selector": selector, "modifier": {**modifier, "keywords": []},
    }


def _lower_keywords(ability):
    _simple_shell(ability)
    if (ability.provenance.get("template_id") != "printed-keyword-list-v1" or ability.active_zone != "battlefield"
            or ability.effects or ability.destination is not None or not ability.capability_dependencies):
        raise PackError("unsupported empty static or keyword ability")
    coverage = set(ability.coverage).difference(("generated_oracle_ir", "activated_ability"))
    normalize = {name.replace(" ", "_"): name for name in KEYWORDS}
    names = {normalize.get(value.replace("-", "_").replace(" ", "_")) for value in coverage}
    if not names or None in names:
        raise PackError(f"unsupported compiled printed keyword {sorted(coverage)!r}")
    return names


def _lower_ability(ability, types, subtypes):
    spell_form = bool(types.intersection(("instant", "sorcery")))
    if ability.requires_arbiter or ability.trust_level != "trusted":
        raise PackError("ability lacks current trusted runtime admission")
    if ability.event == "intrinsic_ability" and "land" in types:
        return _lower_intrinsic_mana(ability, subtypes), None, set()
    if ability.event == "activate":
        return _lower_activated_mana(ability), None, set()
    if ability.event == "characteristics.evaluate":
        wire, modifier = _lower_static(ability)
        return wire, modifier, set()
    if ability.event == "continuous":
        return None, None, _lower_keywords(ability)
    if ability.event == "permanent.enter.self":
        _simple_shell(ability)
        if (ability.active_zone != "battlefield" or ability.destination is not None or not ability.effects
                or "current_ability_fragment_required" not in ability.coverage):
            raise PackError("unsupported triggered ability or source identity")
        instructions = [_lower_effect(effect, []) for effect in ability.effects]
        if any(step["op"] != "draw" for step in instructions):
            raise PackError("only the fixed controller draw self-entry trigger is supported")
        return _ability_wire(ability.key, {"kind": "triggered", "event": "self_entered_battlefield"},
                             instructions=instructions), None, set()
    if ability.event == "resolve" and "land" not in types:
        _simple_shell(ability, target_free=not spell_form)
        targets = _targets(ability.target_schema)
        destination = "graveyard" if spell_form else "battlefield"
        if (ability.active_zone != "stack" or ability.destination != destination
                or spell_form != bool(ability.effects)):
            raise PackError("unsupported spell body, timing or destination")
        instructions = [_lower_effect(effect, targets) for effect in ability.effects]
        return _ability_wire(ability.key, {"kind": "spell"}, targets=targets, instructions=instructions), None, set()
    raise PackError(f"unsupported ability event {ability.event!r}")


def _stats(record, creature):
    values = (record.power, record.toughness)
    if not creature and values == (None, None):
        return values
    if not creature or any(type(value) is not str or re.fullmatch(r"-?[0-9]+", value) is None for value in values):
        raise PackError("requires fixed printed power and toughness")
    stats = tuple(int(value) for value in values)
    if not all(_fixed_int(value) for value in stats):
        raise PackError("printed power or toughness exceeds native bounds")
    return stats


def inspect_abilities(record, program):
    """Use the game pack lowering rules and keep successful and rejected ability rows."""
    types, subtypes, _ = type_parts(record.type_line)
    findings = []
    abilities = []
    keywords = set()
    modifiers = []
    for ability in program.abilities:
        span = ability.provenance.get("source_span") or {}
        finding = {
            "key": ability.key, "ability_id": ability.ability_id, "line": span.get("line"),
            "event": ability.event, "active_zone": ability.active_zone,
            "template": ability.provenance.get("template_id"), "capabilities": sorted(ability.capability_dependencies),
            "effect_ops": [effect.get("op") for effect in ability.effects],
            "handler_ids": [handler.get("handler_id") for handler in ability.handlers],
            "effect_shape_keys": [sorted(effect) for effect in ability.effects],
            "handler_schema_versions": [handler.get("schema_version") for handler in ability.handlers],
            "target_schema_keys": sorted(ability.target_schema or {}),
            "cost_schema_keys": sorted(ability.cost_schema or {}),
            "event_condition_keys": sorted(ability.event_condition or {}),
        }
        try:
            wire, modifier, printed = _lower_ability(ability, types, subtypes)
        except PackError as error:
            upstream = ability.requires_arbiter or ability.trust_level != "trusted"
            finding.update(status="blocked_upstream" if upstream else "blocked_native", reason=str(error))
        else:
            finding["status"] = "lowered"
            if wire is not None:
                abilities.append(wire)
                finding["native_kind"] = wire["kind"]["kind"]
                finding["native_ops"] = [node["op"] for node in wire["instructions"]]
            if modifier is not None:
                modifiers.append(modifier)
            if printed:
                keywords.update(printed)
                finding["native_kind"] = "printed_keywords"
                finding["keywords"] = sorted(printed)
        findings.append(finding)
    return abilities, modifiers, keywords, findings


def lower_card(record, program, *, inspected=None):
    """Lower a source-matching, capability-closed artifact already checked by preflight."""
    types, subtypes, super_types = type_parts(record.type_line)
    type_words = set(re.split(r"[—–-]", record.type_line, maxsplit=1)[0].casefold().split())
    if (record.layout != "normal" or record.faces or not types or not types <= CARD_TYPES
            or not super_types <= {"basic", "legendary"} or type_words != types.union(super_types)
            or record.loyalty is not None or record.defense is not None
            or len(program.faces) != 1 or program.faces[0].face_id != "front"):
        raise PackError("unsupported printed card form, type, supertype or face")
    land = "land" in types
    spell_form = bool(types.intersection(("instant", "sorcery")))
    if ((land or spell_form) and len(types) != 1) or ("basic" in super_types and not land):
        raise PackError("unsupported card type combination")
    if ((land and record.mana_cost) or (not land and not record.mana_cost)):
        raise PackError("unsupported empty or nonempty printed mana cost for card form")
    fixed, complex_symbols = mana_cost_to_vector(record.mana_cost, printed=True)
    if complex_symbols or any(not 0 <= amount <= 65535 for amount in fixed.values()):
        raise PackError(f"unsupported printed mana price {record.mana_cost!r}")
    if not set(record.color_identity) <= set(COLORS).difference(("C",)):
        raise PackError("unsupported printed color identity")
    power, toughness = _stats(record, "creature" in types)

    abilities, static_modifiers, keywords, findings = inspected if inspected is not None else inspect_abilities(record, program)
    for finding in findings:
        if finding["status"] != "lowered":
            location = f"{finding['ability_id']} (line {finding['line'] or '?'})"
            raise PackError(f"{location}: {finding['reason']}")
    if keywords != {keyword.casefold() for keyword in record.keywords} or keywords and "creature" not in types:
        raise PackError("printed keywords do not match the supported, compiled keyword closure")

    spell_count = sum(ability["kind"]["kind"] == "spell" for ability in abilities)
    mana_count = sum(ability["kind"]["kind"] == "mana" for ability in abilities)
    if spell_count > 1 or mana_count > 1 or (land and (spell_count or mana_count != 1)) or (spell_form and spell_count != 1):
        raise PackError("unsupported or incomplete casting or fixed mana program inventory")
    if not land and not spell_count:
        abilities.insert(0, _ability_wire(f"{record.oracle_id}:spell:front", {"kind": "spell"}))
    return {
        "id": record.oracle_id, "name": record.name, "card_types": sorted(types),
        "legendary": "legendary" in super_types, "basic": "basic" in super_types, "token": False,
        "subtypes": sorted(subtypes), "power": power, "toughness": toughness,
        "keywords": sorted(KEYWORDS[name] for name in keywords),
        "color_identity": [wire for symbol, wire in COLORS.items() if symbol in record.color_identity],
        "mana_cost": None if land else {"generic": fixed["GENERIC"], "colored": [fixed[key] for key in COLORS]},
        "abilities": abilities, "static_modifiers": static_modifiers,
        "source": {"oracle_source_hash": program.oracle_source_hash, "rulings_source_hash": program.rulings_source_hash,
                   "card_program_fingerprint": program.fingerprint, "commander_legal": record.legalities.get("commander") == "legal"},
    }
