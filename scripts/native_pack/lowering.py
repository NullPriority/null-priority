"""Lower the supported subset of trusted V2 descriptors into the native pack wire."""

import re

from quorune.basic_land_types import BASIC_LAND_MANA
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.oracle_source_text import without_ability_word_label
from quorune.oracle_ir import ORACLE_COMPILER_VERSION
from quorune.semantic_runtime.activated_abilities import is_structural_activated_ability_catalog_program

from .context import CARD_TYPES, COLORS, KEYWORDS, LoweringContext, PackError

from .targets import ANY_TARGET, ONE_CREATURE, ONE_PLAYER


def _instruction_nodes(operations):
    for operation in operations:
        yield operation
        if operation["op"] == "sequence":
            yield from _instruction_nodes(operation["body"])
        if operation["op"] == "conditional":
            yield from _instruction_nodes(operation["then_body"])
            yield from _instruction_nodes(operation["else_body"])


def _authored_action_tags(record, wire, token_definitions, version):
    if wire is None or record.faces:
        return set()
    declared = {keyword.casefold() for keyword in record.keywords}
    bodies = [wire["instructions"], *(mode["instructions"] for mode in wire.get("modes", ()))]
    operations = [operation for body in bodies for operation in _instruction_nodes(body)]
    names = set()
    if "scry" in declared and any(
        operation["op"] == "library" and operation["instruction"]["kind"] == "scry" for operation in operations
    ):
        names.add("scry")
    if version >= 5:
        operation_tags = {operation["op"] for operation in operations}
        if "regenerate_source" in operation_tags:
            operation_tags.add("regenerate")
        names.update(declared.intersection(operation_tags, {"regenerate", "echo"}))
        if "treasure" in declared and any(
            token["card_types"] == ["artifact"] and token["subtypes"] == ["treasure"]
            for token in token_definitions.values()
        ):
            names.add("treasure")
    return names


def _nonmana_search_land(ability):
    activation = ability["kind"].get("activation")
    if activation is None or ability["targets"] or ability.get("costs") or ability.get("modes"):
        return False
    return (activation.get("access", "battlefield_controller") == "battlefield_controller"
            and activation["timing"] == "priority" and activation.get("spend_restriction") is None
            and activation["result"] == {"kind": "stack"}
            and activation["cost"] == {
                "mana": {"generic": 0, "colored": [0] * 6}, "tap_source": True, "sacrifice_source": True,
            }
            and ability["instructions"] == [{
                "op": "library", "instruction": {"kind": "search_basic_land", "destination": "battlefield_tapped"},
            }])


def _fixed_intrinsic_land_inventory(abilities, subtypes, oracle_id):
    from .activated_actions import fixed_one

    expected = {f"{oracle_id}:static:front:intrinsic-mana-{subtype}":
                _ability_wire(f"{oracle_id}:static:front:intrinsic-mana-{subtype}", fixed_one(BASIC_LAND_MANA[subtype]))
                for subtype in subtypes.intersection(BASIC_LAND_MANA)}
    emitted = [ability for ability in abilities
               if ability["kind"].get("activation", {}).get("result", {}).get("kind") == "mana"]
    return len(expected) == len(emitted) and {ability["id"]: ability for ability in emitted} == expected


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


def _ability_wire(key, kind, *, targets=None, instructions=None, costs=None, modes=None, mode_count=None,
                  target_groups=None):
    wire = {"id": key, "kind": kind, "targets": targets or [], "instructions": instructions or []}
    if costs is not None:
        wire["costs"] = costs
    if modes:
        wire["modes"] = modes
    if mode_count is not None:
        wire["mode_count"] = mode_count
    if target_groups:
        wire["target_groups"] = target_groups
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


def _lower_keywords(ability, *, activated_keywords=False, v4=False, v6=False, typed_protection=False):
    _simple_shell(ability, handlers=typed_protection)
    if (ability.provenance.get("template_id") != "printed-keyword-list-v1" or ability.active_zone != "battlefield"
            or ability.effects or ability.destination is not None or not ability.capability_dependencies):
        raise PackError("unsupported empty static or keyword ability")
    coverage = set(ability.coverage).difference(("generated_oracle_ir", "activated_ability"))
    normalize = {name.replace(" ", "_"): name for name in KEYWORDS}
    if activated_keywords:
        normalize["equip"] = "equip"
    if v4:
        normalize["cycling"] = "cycling"
    if typed_protection:
        normalize["protection"] = "protection"
        coverage.discard("runtime_static_handler")
    names = {normalize.get(value.replace("-", "_").replace(" ", "_")) for value in coverage}
    if not names or None in names:
        raise PackError(f"unsupported compiled printed keyword {sorted(coverage)!r}")
    if "banding" in names:
        from quorune.banding_model import BANDING_CAPABILITY

        if not v6 or BANDING_CAPABILITY not in ability.capability_dependencies:
            raise PackError("Banding lacks the V6 printed combat capability")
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


def _lower_cast_cost_modifier(context, ability):
    """Route ``cast.cost.modify`` cleanly through ``cast_permissions.lower_cost_modifier``."""
    from quorune.object_predicate import ObjectQuerySpec

    from . import cast_permissions
    from .predicates import lower_object_predicate

    result = cast_permissions.lower_cost_modifier(context, ability)
    if result is None:
        return None
    if result.get("kind") == "cast_cost":
        return result
    typed = result["typed"]
    (query,) = typed.predicates_any
    power = typed.minimum_spell_power
    if typed.schema_version == 4:
        if (type(power) is not int or not 0 <= power < 2**31
                or query != ObjectQuerySpec(types_all=("creature",))
                or "casting.cost.modifier.minimum_spell_power" not in ability.capability_dependencies):
            raise PackError("unsupported fixed power-based cast reduction operands")
    elif typed.schema_version != 2 or context.schema_version < 5 or power is not None:
        raise PackError("unsupported fixed cast reduction modifier version")
    predicate = lower_object_predicate(
        query.to_dict(),
        zones=["stack"],
        power=None if power is None else {"at_least": power},
        schema_version=context.schema_version,
    )
    return {
        "kind": "cast_cost",
        "modifier": {"predicate": predicate, "generic_reduction": result["generic_reduction"]},
    }


def _lower_v2_ability(context, ability, types, subtypes):
    from . import activated_actions, attachments, continuous, damage_rules, targets, triggers

    structural_catalog = is_structural_activated_ability_catalog_program(ability)
    if ability.requires_arbiter or ability.trust_level != "trusted" and not structural_catalog:
        raise PackError("ability lacks current trusted runtime admission")
    v3 = context.schema_version >= 3
    v4 = context.schema_version >= 4
    v5 = context.schema_version >= 5
    v6 = context.schema_version >= 6
    if v6 and ability.event == "intrinsic_entry":
        from . import entry

        if entry_kind := entry.lower_intrinsic_entry_counter(context, ability):
            if ability.effects or ability.target_schema is not None:
                raise PackError("intrinsic entry counter cannot erase effects or targets")
            return _ability_wire(ability.key, entry_kind), None, set()
    if v6 and ability.event == "game.setup":
        from . import registration

        if permission := registration.lower_commander_permission(context, ability):
            marker = permission.get("pairing")
            if marker is not None and not context.record.faces:
                context.qualified_keyword_tags = tuple(sorted(
                    {marker, "partner" if marker.startswith("partner") else marker}.intersection(
                        keyword.casefold() for keyword in context.record.keywords
                    )
                ))
            return _ability_wire(ability.key, {"kind": "commander_permission", "permission": permission}), None, set()
    if v6 and ability.event == "untap.phasing":
        from quorune.compiler.descriptor_template_common import descriptor_envelope
        from quorune.phasing_model import PHASING_CAPABILITY, PHASING_EVENT, PHASING_HANDLER_ID

        _simple_shell(ability, handlers=True)
        if (ability.active_zone != "battlefield" or ability.effects or ability.destination is not None
                or ability.provenance.get("template_id") != "printed-untap-phasing-v1"
                or tuple(ability.capability_dependencies) != (PHASING_CAPABILITY,)
                or "typed_untap_phasing" not in ability.coverage
                or tuple(ability.handlers) != (descriptor_envelope(PHASING_HANDLER_ID, PHASING_EVENT),)):
            raise PackError("Phasing lacks its exact compiled untap lifecycle declaration")
        return None, None, {"phasing"}
    if v5:
        from . import cast_permissions, combat_declaration_grants, combat_keyword

        if v6:
            if armor := attachments.lower_umbra(context, ability):
                return _ability_wire(ability.key, armor), None, {"umbra armor"}
            if participation := combat_declaration_grants.lower_conditional_participation(context, ability):
                return _ability_wire(ability.key, participation), None, set()
        if permission := cast_permissions.lower(context, ability):
            printed = {
                "printed_flash": "flash",
                "flashback": "flashback",
                "escape": "escape",
                "evoke": "evoke",
                "bestow": "bestow",
                "madness": "madness",
                "spectacle": "spectacle",
                "foretell": "foretell",
                "plot": "plot",
                "warp": "warp",
            }.get(permission["permission"]["kind"])
            return _ability_wire(ability.key, permission), None, {printed} if printed else set()
        if mentor := combat_keyword.lower_mentor(context, ability):
            return _ability_wire(
                ability.key, mentor["kind"], targets=mentor["targets"], instructions=mentor["instructions"],
            ), None, {mentor["printed_keyword"]}
        if modifier := combat_declaration_grants.lower_attached(context, ability):
            return _ability_wire(ability.key, modifier), None, set()
    if v3:
        from . import costs, quantities

        if aura := attachments.lower_enchant(context, ability):
            context.aura_enchant = aura
            return None, None, {"enchant"}
        if definition := quantities.lower_effective_power_definition(ability):
            if ability.effects or ability.target_schema is not None or "creature" not in types:
                raise PackError("characteristic definition cannot erase effects or use a noncreature form")
            return _ability_wire(ability.key, {"kind": "stat_definition", "definition": definition}), None, set()
        if ability.event == "zone.change":
            from . import entry

            entry_kind = entry.lower(context, ability)
            if entry_kind is None and v5:
                for fn in (entry.lower_kicked_entry, entry.lower_dynamic_self_entry_counter,
                           entry.lower_opponent_discard_entry):
                    entry_kind = fn(context, ability)
                    if entry_kind is not None:
                        break
            if entry_kind is not None:
                if ability.effects or ability.target_schema is not None:
                    raise PackError("entry rule cannot erase effects or targets")
                return _ability_wire(ability.key, entry_kind), None, set()
    if v4:
        from . import combat_restrictions, mana_rider

        for child in (mana_rider, combat_restrictions):
            if kind := child.lower(context, ability):
                if ability.effects or ability.target_schema is not None or ability.cost_schema is not None:
                    raise PackError("static producer would erase executable source operands")
                return _ability_wire(ability.key, kind), None, set()
        if (kicker := costs.ordinary_kicker(context, ability)) is not None:
            resolving = [candidate.key for candidate in context.program.abilities
                         if candidate.event == "resolve" and context.is_current_face(candidate)]
            if (not resolving and v5 and context.record.layout == "normal" and not context.record.faces
                    and len(context.program.faces) == 1 and context.current_face.face_id == "front"
                    and types and types <= {"creature", "artifact", "enchantment"}):
                resolving = [f"{context.record.oracle_id}:spell:front"]
                context.implicit_spell_cost = {"kicker": kicker}
            if len(resolving) != 1:
                raise PackError("native Kicker needs its unique resolving spell source")
            context.source_link = {"kind": "cast_cost", "ability": resolving[0], "price": kicker}
            return None, None, {"kicker"}
        if structural_catalog and (joined := activated_actions.verified_cycling_shadow(context, ability)):
            if not isinstance(joined, str):
                raise PackError("Cycling companion lacks its exact executable source slot")
            context.source_link = {"kind": "cycling_catalog", "ability": joined}
            return None, None, set()
    if ability.event == "continuous":
        if v6 and (qualified := continuous.lower_printed_qualified_hexproof(context, ability)):
            colors = qualified["modifier"]["hexproof_from"]
            labels = {"hexproof", *(f"hexproof from {color}" for color in colors)}
            if not context.record.faces:
                context.qualified_keyword_tags = tuple(sorted(
                    labels.intersection(keyword.casefold() for keyword in context.record.keywords)
                ))
            return _ability_wire(ability.key, qualified), None, set()
        if v6 and (self_query := continuous.lower_self_query_characteristic_modifier(context, ability)):
            return _ability_wire(ability.key, self_query), None, set()
        protection = continuous.lower_printed_protection(context, ability) if v4 else None
        keywords = _lower_keywords(ability, activated_keywords=True, v4=v4, v6=v6,
                                   typed_protection=protection is not None)
        return _ability_wire(ability.key, protection) if protection is not None else None, None, keywords
    if ability.event == "intrinsic_ability" and "land" in types:
        fixed = _lower_intrinsic_mana(ability, subtypes)
        color = next(symbol for symbol, name in COLORS.items() if name == fixed["kind"]["output"])
        return _ability_wire(ability.key, activated_actions.fixed_one(color)), None, set()

    cost, modes, explicit_keywords = None, None, set()
    if ability.event == "resolve" and "land" not in types:
        spell_form = bool(types.intersection(("instant", "sorcery")))
        if v4 or v3 and ability.cost_schema is not None:
            cost = costs.lower_spell(context, ability)
        if v4 and isinstance(ability.target_schema, dict) and "modes" in ability.target_schema:
            if not spell_form or ability.effects:
                raise PackError("modal source requires its own complete authored spell branches")
            modes = targets.fixed_mode_branches(context, ability.target_schema)
        paired_overload = v5 and isinstance(ability.cost_schema, dict) and set(ability.cost_schema) == {"overload"}
        _simple_shell(ability, target_free=not spell_form and not (v3 and "aura" in subtypes),
                      costs=cost is not None or paired_overload)
        destination = "graveyard" if spell_form else "battlefield"
        if (structural_catalog or ability.active_zone != "stack" or ability.destination != destination
                or spell_form != bool(ability.effects or modes)):
            raise PackError("unsupported spell body, timing or destination")
        alternate = cast_permissions.overload_mana(context, ability) if v5 else None
        if alternate is None:
            kind = {"kind": "spell"}
        else:
            kind = {"kind": "overloaded_spell", "mana": alternate}
            explicit_keywords = {"overload"}
    elif ability.event == "activate":
        if types.intersection(("instant", "sorcery")) and not (v4 and ability.active_zone == "hand"):
            raise PackError("spell-side activated ability has no admitted source scope")
        kind = activated_actions.lower(context, ability)
        if v5 and kind is not None:
            cost = activated_actions.object_costs(context, ability)
    elif ability.event == "cast.cost.modify":
        kind = _lower_cast_cost_modifier(context, ability)
    elif ability.event == "characteristics.evaluate":
        kind = continuous.lower(context, ability)
    elif ability.event == "damage":
        kind = damage_rules.lower(context, ability)
    elif v4 and ability.event == "damage.permission":
        kind = damage_rules.lower_prevention_prohibition(context, ability)
    else:
        if v4:
            from . import tap_subscriptions

            kind = tap_subscriptions.lower(context, ability)
            if kind is None and v6 and ability.event == "mana.tap.production":
                kind = tap_subscriptions.lower_mana_tap_production(context, ability)
        else:
            kind = None
        if kind is None:
            kind = triggers.lower(context, ability)
    if kind is None:
        raise PackError(f"unsupported ability envelope for event {ability.event!r}")
    if ability.event == "activate" and types.intersection(("instant", "sorcery")) and (
        kind.get("activation", {}).get("access") != "cycling_hand"
    ):
        raise PackError("spell-side activation is outside the exact native hand Cycling scope")

    if structural_catalog:
        payload = activated_actions.equip_payload(context, ability)
        if payload is None or ability.effects or kind["kind"] != "activated":
            raise PackError("structural activation catalog does not provide a closed native Equip result")
        target_requirements, instructions = payload
        return _ability_wire(ability.key, kind, targets=target_requirements, instructions=instructions), None, set()

    if kind["kind"] in {"continuous", "qualified_continuous", "qualified_continuous_group", "damage_rule",
                        "cast_cost", "unlimited_hand_size", "umbra_armor"} and (
            ability.effects or ability.target_schema is not None):
        raise PackError("static descriptor cannot erase executable instructions or targets")
    if (
        v6
        and modes is None
        and kind["kind"] == "triggered"
        and isinstance(ability.target_schema, dict)
        and "modes" in ability.target_schema
    ):
        if ability.effects or cost is not None:
            raise PackError("modal triggered ability requires its own complete authored branches")
        modes = targets.fixed_mode_branches(context, ability.target_schema)
    if v3 and kind["kind"] == "triggered" and not modes:
        attached = attachments.lower_attachment_trigger(context, ability)
        if attached is not None:
            target_requirements, instructions = attached
            return _ability_wire(ability.key, kind, targets=target_requirements, instructions=instructions), None, set()
    if modes:
        mode_wires = []
        for mode in modes:
            child = context.for_mode(mode["mode_id"])
            instructions = [_lower_effect(effect, mode["targets"], child.for_instruction(index))
                            for index, effect in enumerate(mode["authoring_effects"])]
            mode_wires.append({"id": mode["mode_id"], "targets": mode["targets"], "instructions": instructions})
        mode_count = None
        if v6 and isinstance(ability.target_schema, dict) and ability.target_schema.get("mode_count", 1) > 1:
            mode_count = ability.target_schema["mode_count"]
        return _ability_wire(ability.key, kind, costs=cost, modes=mode_wires, mode_count=mode_count), None, set()

    if v4 and isinstance(ability.target_schema, dict) and "groups" in ability.target_schema:
        from .allocated_damage import lower_grouped_target_roles

        target_requirements = lower_grouped_target_roles(context, ability.target_schema)
        if target_requirements is None:
            target_requirements = targets.fixed_bite_roles(context, ability.target_schema)
    else:
        target_requirements = targets.lower(context, ability.target_schema)
    instructions = [_lower_effect(effect, target_requirements, context.for_instruction(index))
                    for index, effect in enumerate(ability.effects)]
    if v6 and triggers.soulbond_role(kind) is not None:
        if target_requirements or cost is not None or instructions != [{"op": "soulbond_choice"}]:
            raise PackError("Soulbond entry role lacks its exact non-targeted native choice")
        explicit_keywords.add("soulbond")
    if v6 and "living weapon" in ability.coverage:
        if (kind != {"kind": "triggered", "event": "self_entered_battlefield"}
                or target_requirements or cost is not None or len(instructions) != 1
                or instructions[0].get("op") != "create_token_then_attach_source"):
            raise PackError("Living weapon needs the exact self-entry creation and attachment")
        explicit_keywords.add("living weapon")
    return _ability_wire(ability.key, kind, targets=target_requirements, instructions=instructions, costs=cost), None, explicit_keywords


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


def _compiled_ability_word(face, ability):
    """Capture only an authored label on a fully lowered source-spanned program."""
    provenance = ability.provenance
    span = provenance.get("source_span") or {}
    start, end = span.get("start"), span.get("end")
    if (provenance.get("authored_by") != ORACLE_COMPILER_VERSION or not provenance.get("template_id")
            or type(start) is not int or type(end) is not int or not 0 <= start < end <= len(face.oracle_text)):
        return None
    clause = " ".join(face.oracle_text[start:end].split())
    body = without_ability_word_label(clause)
    if body is None or body == clause:
        return None
    # Use the exact source prefix dropped by the existing Oracle authoring codec.
    label = re.fullmatch(r"(?P<label>.+) [—-] ", clause[:-len(body)])
    return label["label"].casefold() if label is not None else None


def inspect_abilities(record, program, *, context=None):
    """Use the game pack lowering rules and keep successful and rejected ability rows."""
    context = context or LoweringContext(record, program, None, 1)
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
            ability_context = context.for_ability(ability)
            face = ability_context.current_face
            finding["face_id"] = face.face_id
            types, subtypes, _ = type_parts(face.type_line)
            if context.schema_version == 1:
                wire, modifier, printed = _lower_ability(ability, types, subtypes, context=ability_context)
            else:
                wire, modifier, printed = _lower_v2_ability(ability_context, ability, types, subtypes)
                context.accept_children(ability_context)
        except PackError as error:
            upstream = ability.requires_arbiter or ability.trust_level != "trusted"
            finding.update(status="blocked_upstream" if upstream else "blocked_native", reason=str(error))
        else:
            finding["status"] = "lowered"
            if ability_context.qualified_keyword_tags:
                finding["qualified_keyword_tags"] = ability_context.qualified_keyword_tags
            if context.schema_version >= 4:
                if wire is not None and wire["kind"].get("activation", {}).get("access") == "cycling_hand":
                    printed.add("cycling")
                printed.update(_authored_action_tags(
                    record, wire, ability_context.token_definitions, context.schema_version,
                ))
                represented = {"keywords": sorted(KEYWORDS[word] for word in printed if word in KEYWORDS),
                               "equip": "equip" in printed}
                if wire is not None:
                    kind = {"kind": "ability", **represented, "scry": "scry" in printed,
                            "cycling": "cycling" in printed}
                elif ability_context.source_link is not None:
                    kind = ability_context.source_link
                elif ability_context.aura_enchant is not None:
                    kind = {"kind": "aura_enchant"}
                else:
                    kind = {"kind": "printed_keywords", **represented}
                finding["source_slot"] = {"key": ability.key, "source_line": span.get("line"), "representation": kind}
            if wire is not None:
                abilities.append(wire)
                finding["native_kind"] = wire["kind"]["kind"]
                finding["native_ops"] = [node["op"] for node in wire["instructions"]]
                if (context.schema_version >= 2 and finding["native_kind"] == "triggered"
                        or context.schema_version >= 6 and finding["native_kind"] == "qualified_continuous_group"):
                    label = _compiled_ability_word(face, ability)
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
    from . import triggers
    from .costs import read_printed_price

    context = context or LoweringContext(record, program, None, 1)
    if record.layout != "normal" or record.faces or len(program.faces) != 1 or program.faces[0].face_id != "front":
        raise PackError(f"unsupported printed card layout or face structure ({record.layout!r})")
    types, subtypes, super_types = type_parts(record.type_line)
    type_words = set(re.split(r"[—–-]", record.type_line, maxsplit=1)[0].casefold().split())
    supported_supertypes = {"basic", "legendary", "snow"} if context.schema_version >= 5 else {"basic", "legendary"}
    if context.schema_version >= 6 and types == {"enchantment"}:
        supported_supertypes.add("world")
    if "planeswalker" in types or record.loyalty is not None:
        raise PackError("unsupported card type planeswalker (native loyalty/planeswalker validation not yet enabled)")
    if "battle" in types or record.defense is not None:
        raise PackError("unsupported card type battle (native defense/battle validation not yet enabled)")
    if "kindred" in types or "kindred" in type_words or "tribal" in type_words:
        raise PackError("unsupported card type kindred (missing from native CardType enum)")
    if not super_types <= supported_supertypes:
        raise PackError(f"unsupported printed supertype(s) {sorted(super_types - supported_supertypes)!r}")
    if not types or not types <= CARD_TYPES or type_words != types.union(super_types):
        raise PackError(f"unsupported printed card type header {sorted(type_words - CARD_TYPES - supported_supertypes)!r}")
    land = "land" in types
    spell_form = bool(types.intersection(("instant", "sorcery")))
    if "snow" in super_types and spell_form:
        raise PackError("unsupported snow instant or sorcery card form")
    if ((land or spell_form) and len(types) != 1) or ("basic" in super_types and not land):
        raise PackError("unsupported card type combination")
    if ((land and record.mana_cost) or (not land and not record.mana_cost)):
        raise PackError("unsupported empty or nonempty printed mana cost for card form")
    fixed, complex_symbols = read_printed_price(record.mana_cost)
    if (complex_symbols and not (context.schema_version >= 4 and complex_symbols == ["X"])
            or any(not 0 <= amount <= 65535 for amount in fixed.values())):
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
    qualified = {tag for finding in findings for tag in finding.get("qualified_keyword_tags", ())}
    pseudo_keywords = {"equip", "enchant"}
    if context.schema_version >= 4:
        pseudo_keywords |= {"cycling", "kicker", "protection", "scry"}
    if context.schema_version >= 5:
        pseudo_keywords |= {"flash", "flashback", "overload", "mentor", "treasure", "regenerate", "echo"}
    if context.schema_version >= 6:
        pseudo_keywords |= {
            "umbra armor", "soulbond", "living weapon",
            "escape", "evoke", "bestow", "madness", "spectacle", "foretell", "plot", "warp",
        }
        soulbond_roles = sorted(role for ability in abilities
                               if (role := triggers.soulbond_role(ability["kind"])) is not None)
        if (soulbond_roles or "soulbond" in printed_keywords) and (
            soulbond_roles != ["other_entry", "own_entry"] or "soulbond" not in printed_keywords
        ):
            raise PackError("printed Soulbond lacks its two trusted native entry roles")
    native_keywords = keywords - pseudo_keywords
    artifact_indestructible = context.schema_version >= 4 and "artifact" in types and native_keywords == {"indestructible"}
    if (keywords.union(qualified) != printed_keywords - nonfunctional
            or native_keywords and "creature" not in types and not artifact_indestructible
            or context.schema_version < 4 and "shroud" in keywords):
        raise PackError("printed keywords do not match the supported, compiled keyword closure")
    if "equip" in keywords and not any(
        instruction["op"] == "attach_source" for ability in abilities for instruction in ability["instructions"]
    ):
        raise PackError("printed Equip lacks its native cost, target and attach instruction")
    if "cycling" in keywords and not any(
        ability["kind"].get("activation", {}).get("access") == "cycling_hand" for ability in abilities
    ):
        raise PackError("printed Cycling lacks its source-bound hand activation")
    if complex_symbols and not any(ability.get("costs", {}).get("x_units") == 1 for ability in abilities):
        raise PackError("printed X lacks its exact native cost declaration")

    spell_count = sum(ability["kind"]["kind"] == "spell" for ability in abilities)
    mana_count = sum(ability["kind"]["kind"] == "mana" or ability["kind"]["kind"] == "activated"
                     and ability["kind"]["activation"]["result"]["kind"] == "mana" for ability in abilities)
    nonmana_land = (context.schema_version >= 4 and land and "basic" not in super_types and len(abilities) == 1
                    and _nonmana_search_land(abilities[0]))
    multi_intrinsic_land = context.schema_version >= 5 and land and len(subtypes.intersection(BASIC_LAND_MANA)) > 1
    if multi_intrinsic_land and not _fixed_intrinsic_land_inventory(abilities, subtypes, record.oracle_id):
        raise PackError("multiple basic land subtypes need their exact distinct intrinsic mana source slots")
    if (spell_count > 1 or mana_count > 1 and not multi_intrinsic_land
            or land and (spell_count or mana_count != 1) and not (nonmana_land or multi_intrinsic_land)
            or (spell_form and spell_count != 1)):
        raise PackError("unsupported or incomplete casting or fixed mana program inventory")
    defined = [ability["kind"]["definition"]["characteristic"] for ability in abilities if ability["kind"]["kind"] == "stat_definition"]
    if len(set(defined)) != len(defined):
        raise PackError("ambiguous characteristic definitions on the same printed axis")
    power, toughness = _stats(record, "creature" in types, defined)
    aura = context.aura_enchant
    if ("aura" in subtypes) != (aura is not None):
        raise PackError("Aura card requires a complete versioned Enchant declaration")
    aura_target = [{"object": {"predicate": aura["predicate"]}}] if aura is not None else None
    if context.implicit_spell_cost is not None and (land or spell_form or spell_count):
        raise PackError("authored permanent price does not bind the ordinary synthesized spell")
    if not land and not spell_count:
        abilities.insert(0, _ability_wire(f"{record.oracle_id}:spell:front", {"kind": "spell"},
                                         targets=aura_target, costs=context.implicit_spell_cost))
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
    if "snow" in super_types:
        wire["snow"] = True
    if "world" in super_types:
        wire["world"] = True
    if context.schema_version == 1:
        wire["static_modifiers"] = static_modifiers
    else:
        wire["colors"] = [color for symbol, color in COLORS.items() if symbol in record.colors]
    if aura is not None:
        wire["aura_enchant"] = aura
    return wire
