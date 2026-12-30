"""Lower the supported subset of trusted V2 descriptors into the native pack wire."""

import re

from quorune.basic_land_types import BASIC_LAND_MANA
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.oracle_source_text import without_ability_word_label
from quorune.oracle_ir import ORACLE_COMPILER_VERSION
from quorune.semantic_runtime.activated_abilities import is_structural_activated_ability_catalog_program
from quorune.util import mana_cost_to_vector

from .context import CARD_TYPES, COLORS, KEYWORDS, LoweringContext, PackError

from .targets import ANY_TARGET, ONE_CREATURE, ONE_PLAYER


def _fixed_int(value):
    return type(value) is int and -(2**31) <= value < 2**31


def _targets(schema):
    from .targets import lower

    targets = lower(None, schema)
    if any(value not in ("any_target", "creature", "player") for value in targets):
        raise PackError("unsupported target schema in legacy native pack")
    return targets


def _lower_effect(node, targets, context=None):
    from .instructions import lower

    version = context.schema_version if context is not None else 1
    legacy_ops = {"damage", "draw", "bounce", "destroy", "exile", "modify_stats_until_end_of_turn"}
    op = node.get("op")
    if version != 1 or op in legacy_ops and "declared_attacker_recipient_damage" not in node:
        native = lower(context, node, targets)
        if native is not None and (version != 1 or native["op"] != "modify_target"):
            return native
    raise PackError(f"unsupported effect operation/shape {op!r}")


def _ability_wire(key, kind, *, targets=None, instructions=None, costs=None):
    wire = {"id": key, "kind": kind, "targets": targets or [], "instructions": instructions or []}
    if costs is not None:
        wire["costs"] = costs
    return wire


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


def _lower_keywords(ability, *, activated_keywords=False):
    _simple_shell(ability)
    if (ability.provenance.get("template_id") != "printed-keyword-list-v1" or ability.active_zone != "battlefield"
            or ability.effects or ability.destination is not None or not ability.capability_dependencies):
        raise PackError("unsupported empty static or keyword ability")
    coverage = set(ability.coverage).difference(("generated_oracle_ir", "activated_ability"))
    normalize = {name.replace(" ", "_"): name for name in KEYWORDS}
    if activated_keywords:
        normalize["equip"] = "equip"
    names = {normalize.get(value.replace("-", "_").replace(" ", "_")) for value in coverage}
    if not names or None in names:
        raise PackError(f"unsupported compiled printed keyword {sorted(coverage)!r}")
    return names


def _lower_ability(ability, types, subtypes, *, context=None):
    from . import activated_actions, continuous

    spell_form = bool(types.intersection(("instant", "sorcery")))
    if ability.requires_arbiter or ability.trust_level != "trusted":
        raise PackError("ability lacks current trusted runtime admission")
    if ability.event == "intrinsic_ability" and "land" in types:
        return _lower_intrinsic_mana(ability, subtypes), None, set()
    if ability.event == "activate":
        kind = activated_actions.lower_v1(context, ability)
        if kind is None:
            raise PackError("unsupported activation or mana output in legacy native pack")
        return _ability_wire(ability.key, kind), None, set()
    if ability.event == "characteristics.evaluate":
        kind, modifier = continuous.lower_v1(context, ability)
        return _ability_wire(ability.key, kind), modifier, set()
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


def _lower_v2_ability(context, ability, types, subtypes):
    from . import activated_actions, continuous, damage_rules, targets, triggers

    structural_catalog = is_structural_activated_ability_catalog_program(ability)
    if ability.requires_arbiter or ability.trust_level != "trusted" and not structural_catalog:
        raise PackError("ability lacks current trusted runtime admission")
    v3 = context.schema_version >= 3
    if v3:
        from . import attachments, costs, quantities

        if aura := attachments.lower_enchant(context, ability):
            context.aura_enchant = aura
            return None, None, {"enchant"}
        if definition := quantities.lower_effective_power_definition(ability):
            if ability.effects or ability.target_schema is not None or "creature" not in types:
                raise PackError("characteristic definition cannot erase effects or use a noncreature form")
            return _ability_wire(ability.key, {"kind": "stat_definition", "definition": definition}), None, set()
        if ability.event == "zone.change":
            from . import entry

            if entry_kind := entry.lower(context, ability):
                if ability.effects or ability.target_schema is not None:
                    raise PackError("entry rule cannot erase effects or targets")
                return _ability_wire(ability.key, entry_kind), None, set()
    if ability.event == "continuous":
        return None, None, _lower_keywords(ability, activated_keywords=True)
    if ability.event == "intrinsic_ability" and "land" in types:
        fixed = _lower_intrinsic_mana(ability, subtypes)
        color = next(symbol for symbol, name in COLORS.items() if name == fixed["kind"]["output"])
        return _ability_wire(ability.key, activated_actions.fixed_one(color)), None, set()

    cost = None
    if ability.event == "resolve" and "land" not in types:
        spell_form = bool(types.intersection(("instant", "sorcery")))
        if v3 and ability.cost_schema is not None:
            cost = costs.lower_spell(context, ability)
        _simple_shell(ability, target_free=not spell_form and not (v3 and "aura" in subtypes), costs=cost is not None)
        destination = "graveyard" if spell_form else "battlefield"
        if (structural_catalog or ability.active_zone != "stack" or ability.destination != destination
                or spell_form != bool(ability.effects)):
            raise PackError("unsupported spell body, timing or destination")
        kind = {"kind": "spell"}
    elif ability.event == "activate":
        if types.intersection(("instant", "sorcery")):
            raise PackError("spell-side activated ability has no admitted source scope")
        kind = activated_actions.lower(context, ability)
    elif ability.event == "cast.cost.modify":
        kind = activated_actions.lower_cast_cost(context, ability)
    elif ability.event == "characteristics.evaluate":
        kind = continuous.lower(context, ability)
    elif ability.event == "damage":
        kind = damage_rules.lower(context, ability)
    else:
        kind = triggers.lower(context, ability)
    if kind is None:
        raise PackError(f"unsupported ability envelope for event {ability.event!r}")

    if structural_catalog:
        payload = activated_actions.equip_payload(context, ability)
        if payload is None or ability.effects or kind["kind"] != "activated":
            raise PackError("structural activation catalog does not provide a closed native Equip result")
        target_requirements, instructions = payload
        return _ability_wire(ability.key, kind, targets=target_requirements, instructions=instructions), None, set()

    if kind["kind"] in {"continuous", "qualified_continuous", "damage_rule", "cast_cost"} and (
            ability.effects or ability.target_schema is not None):
        raise PackError("static descriptor cannot erase executable instructions or targets")
    if v3 and kind["kind"] == "triggered":
        attached = attachments.lower_attachment_trigger(context, ability)
        if attached is not None:
            target_requirements, instructions = attached
            return _ability_wire(ability.key, kind, targets=target_requirements, instructions=instructions), None, set()
    target_requirements = targets.lower(context, ability.target_schema)
    instructions = [_lower_effect(effect, target_requirements, context.for_instruction(index))
                    for index, effect in enumerate(ability.effects)]
    return _ability_wire(ability.key, kind, targets=target_requirements, instructions=instructions, costs=cost), None, set()


def _stats(record, creature, defined):
    values = (record.power, record.toughness)
    if not creature and values == (None, None):
        return values
    stats = []
    for axis, value in zip(("power", "toughness"), values, strict=True):
        if creature and axis in defined and value == "*":
            stats.append(None)
        elif creature and axis not in defined and type(value) is str and re.fullmatch(r"-?[0-9]+", value):
            stat = int(value)
            if not _fixed_int(stat):
                raise PackError("printed power or toughness exceeds native bounds")
            stats.append(stat)
        else:
            raise PackError("requires fixed printed power and toughness or an exact admitted definition")
    return stats


def _compiled_ability_word(record, ability):
    """Capture a nonfunctional prefix only on an admitted source-spanned trigger."""
    provenance = ability.provenance
    span = provenance.get("source_span") or {}
    start, end = span.get("start"), span.get("end")
    if (provenance.get("authored_by") != ORACLE_COMPILER_VERSION or not provenance.get("template_id")
            or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(record.oracle_text)):
        return None
    clause = " ".join(record.oracle_text[start:end].split())
    body = without_ability_word_label(clause)
    if body is None or body == clause:
        return None
    # Use the exact source prefix dropped by the existing Oracle authoring codec.
    label = re.fullmatch(r"(?P<label>.+) [—-] ", clause[:-len(body)])
    return label["label"].casefold() if label is not None else None


def inspect_abilities(record, program, *, context=None):
    """Use the game pack lowering rules and keep successful and rejected ability rows."""
    context = context or LoweringContext(record, program, None, 1)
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
            if context.schema_version == 1:
                wire, modifier, printed = _lower_ability(ability, types, subtypes, context=context)
            else:
                ability_context = context.for_ability(ability)
                wire, modifier, printed = _lower_v2_ability(ability_context, ability, types, subtypes)
                context.accept_children(ability_context)
        except PackError as error:
            upstream = ability.requires_arbiter or ability.trust_level != "trusted"
            finding.update(status="blocked_upstream" if upstream else "blocked_native", reason=str(error))
        else:
            finding["status"] = "lowered"
            if wire is not None:
                abilities.append(wire)
                finding["native_kind"] = wire["kind"]["kind"]
                finding["native_ops"] = [node["op"] for node in wire["instructions"]]
                if context.schema_version >= 2 and finding["native_kind"] == "triggered":
                    label = _compiled_ability_word(record, ability)
                    if label is not None:
                        finding["nonfunctional_ability_word"] = label
            if modifier is not None:
                modifiers.append(modifier)
            if printed:
                keywords.update(printed)
                finding["native_kind"] = "printed_keywords"
                finding["keywords"] = sorted(printed)
        findings.append(finding)
    return abilities, modifiers, keywords, findings


def lower_card(record, program, *, inspected=None, context=None):
    """Lower a source-matching, capability-closed artifact already checked by preflight."""
    types, subtypes, super_types = type_parts(record.type_line)
    context = context or LoweringContext(record, program, None, 1)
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
    if (not set(record.color_identity) <= set(COLORS).difference(("C",))
            or context.schema_version >= 2 and not set(record.colors) <= set(record.color_identity)):
        raise PackError("unsupported printed color identity")

    abilities, static_modifiers, keywords, findings = inspected if inspected is not None else inspect_abilities(record, program, context=context)
    for finding in findings:
        if finding["status"] != "lowered":
            location = f"{finding['ability_id']} (line {finding['line'] or '?'})"
            raise PackError(f"{location}: {finding['reason']}")
    printed_keywords = {keyword.casefold() for keyword in record.keywords}
    nonfunctional = {finding["nonfunctional_ability_word"] for finding in findings if "nonfunctional_ability_word" in finding}
    if (keywords != printed_keywords - nonfunctional or keywords - {"equip", "enchant"} and "creature" not in types):
        raise PackError("printed keywords do not match the supported, compiled keyword closure")
    if "equip" in keywords and not any(
        instruction["op"] == "attach_source" for ability in abilities for instruction in ability["instructions"]
    ):
        raise PackError("printed Equip lacks its native cost, target and attach instruction")

    spell_count = sum(ability["kind"]["kind"] == "spell" for ability in abilities)
    mana_count = sum(ability["kind"]["kind"] == "mana" or ability["kind"]["kind"] == "activated"
                     and ability["kind"]["activation"]["result"]["kind"] == "mana" for ability in abilities)
    if spell_count > 1 or mana_count > 1 or (land and (spell_count or mana_count != 1)) or (spell_form and spell_count != 1):
        raise PackError("unsupported or incomplete casting or fixed mana program inventory")
    defined = [ability["kind"]["definition"]["characteristic"] for ability in abilities if ability["kind"]["kind"] == "stat_definition"]
    if len(set(defined)) != len(defined):
        raise PackError("ambiguous characteristic definitions on the same printed axis")
    power, toughness = _stats(record, "creature" in types, defined)
    aura = context.aura_enchant
    if ("aura" in subtypes) != (aura is not None):
        raise PackError("Aura card requires a complete versioned Enchant declaration")
    aura_target = [{"object": {"predicate": aura["predicate"]}}] if aura is not None else None
    if not land and not spell_count:
        abilities.insert(0, _ability_wire(f"{record.oracle_id}:spell:front", {"kind": "spell"}, targets=aura_target))
    elif aura_target is not None:
        spell = next(ability for ability in abilities if ability["kind"]["kind"] == "spell")
        if not spell["targets"]:
            spell["targets"] = aura_target
        elif spell["targets"] != aura_target:
            raise PackError("Aura spell and Enchant declaration require identical typed targets")
    wire = {
        "id": record.oracle_id, "name": record.name, "card_types": sorted(types),
        "legendary": "legendary" in super_types, "basic": "basic" in super_types, "token": False,
        "subtypes": sorted(subtypes), "power": power, "toughness": toughness,
        "keywords": sorted(KEYWORDS[name] for name in keywords if name in KEYWORDS),
        "color_identity": [wire for symbol, wire in COLORS.items() if symbol in record.color_identity],
        "mana_cost": None if land else {"generic": fixed["GENERIC"], "colored": [fixed[key] for key in COLORS]},
        "abilities": abilities,
        "source": {"oracle_source_hash": program.oracle_source_hash, "rulings_source_hash": program.rulings_source_hash,
                   "card_program_fingerprint": program.fingerprint, "commander_legal": record.legalities.get("commander") == "legal"},
    }
    if context.schema_version == 1:
        wire["static_modifiers"] = static_modifiers
    else:
        wire["colors"] = [color for symbol, color in COLORS.items() if symbol in record.colors]
    if aura is not None:
        wire["aura_enchant"] = aura
    return wire
