from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace

from ..continuous_effect_model import ContinuousObjectIdentity, Layer
from ..creature_subtypes import canonical_creature_subtype
from ..linked_ability_exile_state import current_linked_ability_exile
from ..linked_exile_characteristic_model import (
    ENTRY_TEMPLATE, EQUIP_LINE, EQUIPPED_POWER, HANDLER_ID, MODIFIER_CAPABILITY, MODIFIER_HANDLER, SELF_STATS,
    STATIC_TEMPLATE, _require_scope, linked_exile_characteristic_candidates, modifier_candidates,
)
from ..replacement.immutable import immutable_fingerprint
from ..linked_exile_return_model import ExiledObjectIdentity, validate_linked_ability_binding
from ..object_query import exact_numeric_characteristic


def descriptor_for_link(binding):
    validate_linked_ability_binding(binding)
    return {"handler_id": HANDLER_ID, "schema_version": 1, "event": "characteristics.evaluate", "binding_id": binding}


def characteristic_link_binding(value):
    if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int:
        raise ValueError("A linked battlefield setting requires its exact descriptor")
    binding = value.get("binding_id")
    if dict(value) != descriptor_for_link(binding):
        raise ValueError("The linked battlefield setting has unexpected fields")
    return binding


def face_up_characteristic_links(state, source, binding):
    identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
    linked = current_linked_ability_exile(SimpleNamespace(state=state), source=identity, ability_pair=binding)
    public = (row for row in linked if not state.cards[row.object_id].face_down)
    return tuple(sorted(public, key=lambda row: (state.cards[row.object_id].zone_timestamp, row.ref), reverse=True))


def resolve_linked_exile_characteristics(host, raw, *, statistics):
    if isinstance(raw, Mapping):
        if statistics is not True:
            raise ValueError("Linked adjustments never replace creature types")
        return linked_modifier_amount(host, raw)
    layer = Layer.POWER_TOUGHNESS if statistics else Layer.COLOR
    for row in linked_exile_characteristic_candidates(raw):
        identity = ExiledObjectIdentity.from_dict(row)
        card = host.state.cards.get(identity.object_id)
        if not identity.matches_exiled_card(card) or card.face_down:
            continue
        data = host._effective_card_data(card, maximum_layer=layer)
        types, subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
        if "creature" not in types:
            continue
        if statistics:
            return tuple(exact_numeric_characteristic(card, data, field) or 0 for field in ("power", "toughness"))
        copied = {canonical_creature_subtype(word) for word in subtypes}
        return tuple(sorted((copied - {None}) | {"shapeshifter"}))
    return None


def modifier_pair(oracle_id, face, scope):
    from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX

    _require_scope(scope)
    for field in (oracle_id, face):
        if type(field) is not str or not field or field != field.strip() or len(field.split(":")) != 1:
            raise ValueError("The linked modifier requires its printed source identity")
    slots = (oracle_id, face, scope, ENTRY_TEMPLATE, 1, STATIC_TEMPLATE, 2)
    return LINKED_ABILITY_BINDING_PREFIX + immutable_fingerprint(slots)[:24]


def modifier_descriptor(pair, scope):

    _require_scope(scope)
    validate_linked_ability_binding(pair)
    return {"handler_id": MODIFIER_HANDLER, "schema_version": 1, "event": "characteristics.evaluate",
            "binding_id": pair, "scope": scope}


def modifier_link(value):
    if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
            or dict(value) != modifier_descriptor(value.get("binding_id"), value.get("scope"))):
        raise ValueError("The linked exile modifier requires its complete descriptor")
    return value["binding_id"], value["scope"]


def modifier_target(scope):
    schema = {"categories": ["permanent"], "types_any": ["creature"], "zones": ["battlefield"]}
    if scope == SELF_STATS:
        return {**schema, "count": 1, "token": False}
    if scope == EQUIPPED_POWER:
        return {**schema, "up_to": 1}
    raise ValueError("Unknown linked creature target")


def modifier_entry_effect(pair, scope):
    from ..linked_exile_return_model import LINKED_ABILITY_TIMING, LINKED_EXILE_RETURN_OPERATION, LinkedExileReturnSpec

    validate_linked_ability_binding(pair)
    exile = {
        "op": LINKED_EXILE_RETURN_OPERATION, "phase": "exile", "binding_id": pair, "cards": "$targets",
        "spec": LinkedExileReturnSpec(schema_version=3, timing=LINKED_ABILITY_TIMING).to_dict(),
    }
    if scope == SELF_STATS:
        return {"op": "offer_optional_effect", "player": "$controller", "effects": [exile]}
    if scope == EQUIPPED_POWER:
        return exile
    raise ValueError("Unknown linked exile movement")


def modifier_entry_requirements(pair, scope, mechanics):
    from .linked_exile_return_shapes import linked_ability_exile_node_capabilities

    effect = modifier_entry_effect(pair, scope)
    if scope == SELF_STATS:
        movement, = effect["effects"]
        extra = ("effect.choice.optional_fixed", "target.permanent.characteristic_predicate")
    else:
        movement = effect
        extra = ("resolution.effect.fixed_homogeneous_target_set",)
    linked = linked_ability_exile_node_capabilities(
        effects=(movement,), target_schema=modifier_target(scope), mechanic_ids=mechanics,
    )
    if not linked:
        raise ValueError("Linked creature exile requires its typed target and movement")
    return tuple(sorted({
        MODIFIER_CAPABILITY, *linked, *extra, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
        "zone.composition.departure_order",
    }))


def modifier_static_requirements(scope):
    common = (MODIFIER_CAPABILITY, "zone.exile.linked_ability_pair")
    if scope == SELF_STATS:
        return common
    if scope == EQUIPPED_POWER:
        return (*common, "combat.block.menace", "attachment.equip.fixed_mana", "continuous.attached.fixed_characteristics")
    raise ValueError("Unrecognized additive modifier")


def _claimed(program):
    return (MODIFIER_CAPABILITY in program.capability_dependencies
            or program.provenance.get("template_id") in (ENTRY_TEMPLATE, STATIC_TEMPLATE)
            or any(d.get("handler_id") == MODIFIER_HANDLER for d in program.handlers))


def _slot(program, role, position):
    provenance = program.provenance
    face = provenance.get("face_id")
    line = provenance.get("source_span")
    if (type(face) is not str or not face.strip() or face != face.strip() or len(face.split(":")) != 1
            or not isinstance(line, Mapping) or any(type(line.get(k)) is not int for k in ("start", "end", "line"))
            or line["line"] != position or line["start"] < 0 or line["end"] <= line["start"]
            or program.ability_id != f"{role}:{face}:n{line['line']}"
            or program.key != f"{program.oracle_id}:{program.ability_id}"
            or program.active_zone != "battlefield" or program.cost_schema is not None
            or program.trigger_limit is not None or program.event_condition is not None
            or program.destination is not None or provenance.get("granted_only") or "components" in provenance):
        raise ValueError("Linked modifier changed its printed slot or timing")
    return face


def _entry_scope(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    face = _slot(program, "trigger", 1)
    if (program.provenance.get("template_id") != ENTRY_TEMPLATE or program.event != "permanent.enter.self"
            or program.handlers or len(program.effects) != 1 or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Linked modifier needs its original self-entry trigger")
    scope = SELF_STATS if program.effects[0].get("op") == "offer_optional_effect" else EQUIPPED_POWER
    pair = modifier_pair(program.oracle_id, face, scope)
    if (immutable_fingerprint(program.target_schema) != immutable_fingerprint(modifier_target(scope))
            or immutable_fingerprint(program.effects) != immutable_fingerprint((modifier_entry_effect(pair, scope),))):
        raise ValueError("Linked exile has a different target, payment, optionality or pair")
    return scope, pair


def _reader_scope(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    face = _slot(program, "static", 2)
    if (program.event != "characteristics.evaluate" or len(program.handlers) != 1 or program.effects
            or program.target_schema is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or program.provenance.get("template_id") != STATIC_TEMPLATE):
        raise ValueError("A linked adjustment requires its original static ability")
    pair, scope = modifier_link(program.handlers[0])
    if pair != modifier_pair(program.oracle_id, face, scope):
        raise ValueError("The linked adjustment does not match the source of exile")
    return scope, pair


def _movement_suppliers(scope):
    from ..linked_exile_return_model import LINKED_EXILE_RETURN_CAPABILITY, LINKED_EXILE_RETURN_OPERATION
    from ..semantic_choices.composition_order import CompositionOrderHandler
    from ..semantic_choices.defaults import default_semantic_choice_registry
    from ..semantic_choices.optional_effect import OptionalEffectHandler
    from ..semantic_runtime import default_semantic_handler_registry

    choices = default_semantic_choice_registry()
    required = (CompositionOrderHandler(),)
    if scope == SELF_STATS:
        required += (OptionalEffectHandler(),)
    for expected in required:
        actual = choices.handler_for_operation(expected.operation)
        if type(actual) is not type(expected) or type(actual.schema_version) is not int or actual != expected:
            raise ValueError("Missing linked exile decision owner")
    movement = default_semantic_handler_registry().describe(LINKED_EXILE_RETURN_OPERATION)
    if (not movement or type(movement.get("schema_version")) is not int or movement["schema_version"] != 1
            or movement.get("operation") != LINKED_EXILE_RETURN_OPERATION
            or LINKED_EXILE_RETURN_CAPABILITY not in movement.get("capability_dependencies", ())):
        raise ValueError("Missing linked exile movement owner")


def modifier_requirements(program):
    if not _claimed(program):
        return ()
    if program.provenance.get("template_id") == ENTRY_TEMPLATE:
        scope, pair = _entry_scope(program)
        _movement_suppliers(scope)
        return modifier_entry_requirements(pair, scope, program.coverage)
    from ..semantic_runtime.continuous_components import default_continuous_effect_component_registry

    scope, _ = _reader_scope(program)
    registry = default_continuous_effect_component_registry()
    registered = registry.describe(MODIFIER_HANDLER)
    if (not registered or type(registered.get("schema_version")) is not int or registered["schema_version"] != 1
            or registered.get("family") != MODIFIER_CAPABILITY or registered.get("event") != program.event
            or tuple(registered.get("capability_dependencies", ())) != (MODIFIER_CAPABILITY,)):
        raise ValueError("Missing linked exile modifier owner")
    registry.validate(program.handlers[0])
    return modifier_static_requirements(scope)


def _validate_equip(keyword, carrier, face):
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (_slot(keyword, "static", 3) != face or keyword.event != "continuous" or keyword.handlers or keyword.effects
            or keyword.provenance.get("template_id") != "printed-keyword-list-v1"
            or "equip" not in keyword.coverage or "attachment.equip.fixed_mana" not in keyword.capability_dependencies
            or carrier.provenance.get("template_id") != "activated-ability-catalog-v1"
            or carrier.event != "activate" or carrier.active_zone != "battlefield" or carrier.effects
            or len(carrier.handlers) != 1):
        raise ValueError("A linked equipment requires a separate current equip ability")
    ability = ActivatedAbilityCatalogHandler().validate(carrier.handlers[0])
    target = {"zones": ["battlefield"], "categories": ["permanent"], "creature": True, "controller": "you", "count": 1}
    if (ability.ability_id != "ab3" or type(ability.line_index) is not int or ability.line_index != 2
            or carrier.ability_id != f"ability:catalog:{face}:{ability.ability_id}"
            or carrier.key != f"{carrier.oracle_id}:catalog:{face}:ability:{ability.ability_id}"
            or ability.builtin_semantic_key != "builtin:equip" or ability.oracle_line != EQUIP_LINE
            or ability.cost_text != "{2}" or ability.mana.get("GENERIC") != 2 or sum(ability.mana.values()) != 2
            or ability.sorcery_speed is not True or not ability.compiled_cost or ability.activation_conditions
            or ability.tap_source or ability.untap_source or ability.choices or ability.sacrifice_source
            or ability.zones != ("battlefield",) or immutable_fingerprint(ability.target_schema) != immutable_fingerprint(target)):
        raise ValueError("A linked equipment lost its printed equip price or controlled target")


def validate_modifier_pair(programs):
    if not any(_claimed(program) for program in programs):
        return
    by_template = {p.provenance.get("template_id"): p for p in programs}
    entry, reader = by_template.get(ENTRY_TEMPLATE), by_template.get(STATIC_TEMPLATE)
    if entry is None or reader is None or len(by_template) != len(programs):
        raise ValueError("A linked modifier requires exactly one producer and reader")
    scope, pair = _entry_scope(entry)
    if (scope, pair) != _reader_scope(reader) or len(programs) != (4 if scope == EQUIPPED_POWER else 2):
        raise ValueError("Unpaired or competing linked modifier")
    for key in ("face_id", "source_oracle_hash", "source_rulings_hash"):
        value = entry.provenance.get(key)
        if type(value) is not str or not value or any(p.provenance.get(key) != value for p in programs):
            raise ValueError("A linked modifier requires a common printed face and source")
    if (any(p.oracle_id != entry.oracle_id for p in programs)
            or not entry.provenance.get("semantic_hash")
            or entry.provenance["semantic_hash"] != reader.provenance.get("semantic_hash")
            or any(not set(modifier_requirements(p)) <= set(p.capability_dependencies) for p in (entry, reader))):
        raise ValueError("An exile or modifier supplier is missing")
    if scope == EQUIPPED_POWER:
        _validate_equip(by_template["printed-keyword-list-v1"], by_template["activated-ability-catalog-v1"],
                        entry.provenance["face_id"])


def linked_modifier_amount(host, value):
    """CR 607.3. Count each current public exile incarnation exactly once."""
    source, rows = modifier_candidates(value)
    validate_linked_ability_binding(value["binding_id"])
    card = host.state.cards.get(source.object_id)
    if card is None or card.zone != "battlefield" or card.logical_object_id != source.logical_object_id:
        return 0, 0
    linked = set(face_up_characteristic_links(host.state, card, value["binding_id"]))
    self_stats = value["scope"] == SELF_STATS
    power = toughness = 0
    for identity in ExiledObjectIdentity.decode_batch(rows):
        other = host.state.cards.get(identity.object_id)
        if identity not in linked or not identity.matches_exiled_card(other) or other.face_down:
            continue
        data = host._effective_card_data(other, maximum_layer=Layer.POWER_TOUGHNESS)
        if self_stats and "creature" not in host._type_parts(str(data.get("type_line") or ""))[0]:
            continue
        power += exact_numeric_characteristic(other, data, "power") or 0
        if self_stats:
            toughness += exact_numeric_characteristic(other, data, "toughness") or 0
    return power, toughness


def matches_optional_exile_order(host, item, program, retained, pointer, request):
    """Recognize only the accepted, revalidated child of the nontoken entry trigger."""
    if pointer != 1 or program.provenance.get("template_id") != ENTRY_TEMPLATE:
        return False
    from ..errors import GameRuleError

    try:
        scope, _ = _entry_scope(program)
        group = tuple(host.semantics.programs_for_oracle(program.oracle_id))
        validate_modifier_pair(group)
        reader, = (p for p in group if p.provenance.get("template_id") == STATIC_TEMPLATE)
        if (scope != SELF_STATS or program not in group or not host.semantic_program_is_current_trusted(reader)
                or item.kind != "triggered_ability" or item.semantic_key != program.key
                or not host.state.stack or host.state.stack[-1].ref != item.ref
                or request.actor != item.controller or item.controller not in host.active_seats
                or request.destination != "exile" or request.transition_kind != "ordinary"):
            raise ValueError("Linked exile ordering requires the original resolving source")
        context = item.context
        root = request.root_state
        ref = root["ref"]
        target = host.state.cards[root["object_id"]]
        source = host.state.cards[item.source_object_id]
        snapshot = context["target_snapshots"][ref]
        if (context.get("currently_resolving") is not True or context.get("targets_revalidated") is not True
                or context.get("event") != "permanent.enter" or context.get("card") != source.ref
                or not context.get("source_logical_object_id")
                or context.get("card_object_identity") != context["source_logical_object_id"]
                or tuple(item.targets) != (ref,) or target.ref != ref or target.zone != "battlefield"
                or target.phased_out or target.is_token or target.permanent_composition is None
                or snapshot.get("object_id") != target.object_id
                or type(snapshot.get("zone_change_counter")) is not int
                or not host._target_identity_matches_snapshot(ref, snapshot)):
            raise ValueError("Changed source or merged target of a linked exile")
        original = host._semantic_value(program.effects[0], item)
        child, = original["effects"]
        if (original["player"] != item.controller or tuple(child["cards"]) != (ref,)
                or immutable_fingerprint(child) != immutable_fingerprint(retained)):
            raise ValueError("Changed optional linked movement")
        request.validate_current(host.state)
        return True
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise GameRuleError("Invalid optional linked exile order") from exc
