"""Use original pre-exile power, then actual returned toughness at the next upkeep."""

from collections.abc import Mapping

from ..errors import GameRuleError
from ..linked_exile_return_model import OWNER_FRONT_FACE_UP_RETURN_VERSION, ExiledObjectIdentity, LinkedExileReturnSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..selection.target_query import target_identity_matches_snapshot
from ..zone_transitions import ZoneTransitionOwner


FIELD = "linked_power_toughness_exile"
CAPABILITY = "zone.linked_exile_return.power_draw_upkeep_toughness_discard"
MECHANIC = "exile-power-draw-upkeep-return-toughness-discard"
TEMPLATE = MECHANIC + "-v1"
RECEIPT = "linked_exile_power_and_card"
RETURN_RECEIPT = "returned_card_toughness"
RETURN_SPEC = LinkedExileReturnSpec(schema_version=OWNER_FRONT_FACE_UP_RETURN_VERSION)
TARGET = FrozenMap({"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                    "types_any": ["creature"]})
DEPENDENCIES = (
    CAPABILITY, "zone.linked_exile_return.fixed", "zone.change.destination_replacement",
    "choice.affected_player.fixed_controller_discard", "zone.draw.library_to_hand",
    "target.revalidate_resolution", "trigger.placement.apnap", "trigger.effect.fixed_event",
)
BASE = {"op", FIELD, "schema_version"}
RUNTIME_FIELDS = {"_runtime_source", "_replacement_selections", "_aura_target_refs", "reason"}


def _instruction(operation, phase, **fields):
    return {"op": operation, FIELD: phase, "schema_version": 1, **fields}


def capturing_effects():
    return (
        _instruction("linked_exile_return", "exile", card="$target.0"),
        _instruction("draw", "draw"),
        _instruction("delayed_trigger", "schedule"),
    )


def compiled_result(text):
    expected = ("exile target creature. you draw cards equal to that creature's power. at the beginning of your next upkeep, "
                "return that card to the battlefield under its owner's control. if you do, discard cards equal to that creature's toughness.")
    if " ".join(text.casefold().replace("’", "'").split()) != expected:
        return None
    return TEMPLATE, capturing_effects(), thaw_value(TARGET), (MECHANIC, "cr-115-targets")


def node_capabilities(*, effects: tuple, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or not isinstance(target_schema, Mapping)
            or type(target_schema.get("count")) is not int or FrozenMap(target_schema) != TARGET
            or any(type(effect.get("schema_version")) is not int for effect in effects)
            or tuple(thaw_value(effects)) != capturing_effects()):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    dependencies = node_capabilities(effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
    if (not dependencies or (program.event, program.active_zone) != ("resolve", "stack")
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Characteristic exile requires its complete original spell")
    return dependencies


def is_closed_program(program):
    try:
        dependencies = program_dependencies(program)
    except ValueError:
        return False
    return bool(dependencies) and set(dependencies) <= set(program.capability_dependencies)


def _trusted_spell(host, key):
    program = host.semantics.get(key)
    if program is None or not is_closed_program(program) or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Characteristic exile lost its original strictly admitted spell")
    return program


def _stack_item(host, effect, actor):
    runtime = effect.get("_runtime_source")
    item = next((row for row in host.state.stack if isinstance(runtime, Mapping)
                 and row.ref == runtime.get("stack_ref")), None)
    if item is None or item.controller != actor or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Characteristic exile requires its actual resolving stack object")
    return item


def validate_bound_exile(effect):
    if (set(effect) - RUNTIME_FIELDS != BASE | {"card"} or effect.get("op") != "linked_exile_return"
            or effect.get(FIELD) != "exile" or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != 1 or type(effect["card"]) is not str or not effect["card"]):
        raise ValueError("Characteristic exile requires one original legal creature target")


def apply_exile(host, effect, *, actor, reason):
    validate_bound_exile(effect)
    item = _stack_item(host, effect, actor)
    _trusted_spell(host, item.semantic_key)
    ref = effect["card"]
    snapshot = item.context.get("target_snapshots", {}).get(ref)
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("targets_revalidated") is not True
            or RECEIPT in item.context or ref not in item.targets or not isinstance(snapshot, Mapping)
            or not target_identity_matches_snapshot(host, ref, snapshot)):
        raise GameRuleError("Characteristic exile must use one unspent original legal target")
    target = host._resolve_object(actor, ref, zones={"battlefield"})
    power = max(0, host._numeric_stat(target.object_id, "power"))
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        ((target.object_id, "exile"),), reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    exiled = [ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id).to_dict()
              for card in moved if card.zone == "exile" and card.is_card_object and not card.is_token and not card.is_spell_copy]
    item.context[RECEIPT] = {"power": power, "objects": exiled}
    return tuple(card.ref for card in moved if card.zone == "exile")


def _upkeep_effects(semantic_key, objects):
    return [
        _instruction("return_linked_exiled_objects", "return", source_key=semantic_key,
                     objects=objects, spec=RETURN_SPEC.to_dict()),
        _instruction("choose_cards_apnap", "discard", source_key=semantic_key),
    ]


def _original_upkeep(host, item, effect):
    _trusted_spell(host, effect.get("source_key"))
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.context.get("event") != "step.begin"
            or item.context.get("currently_resolving") is not True):
        raise GameRuleError("The return belongs to its original resolving delayed upkeep trigger")
    ref = item.context.get("delayed_trigger_ref")
    candidates = [row for row in host.state.delayed_triggers if row.ref == ref]
    if len(candidates) != 1:
        raise GameRuleError("The original delayed trigger is unavailable")
    trigger, = candidates
    saved = trigger.stack_template.get("context", {}).get("dynamic_effects", ())
    live = item.context.get("dynamic_effects", ())
    if (trigger.active or not trigger.once or trigger.event_kind != "step.begin"
            or dict(trigger.condition) != {"player": trigger.controller, "step": "upkeep"}
            or len(saved) != 2 or thaw_value(live) != thaw_value(saved)
            or (item.kind == "triggered_ability" and item.controller != trigger.controller)):
        raise GameRuleError("The return changed its original upkeep trigger")
    return saved


def _capture_receipt(item, raw):
    if raw.get(FIELD) not in {"draw", "schedule"}:
        raise GameRuleError("Characteristic exile has an unknown original instruction")
    original = capturing_effects()[1 if raw[FIELD] == "draw" else 2]
    if FrozenMap(raw) != FrozenMap(original) or item.kind not in {"spell", "spell_copy"}:
        raise GameRuleError("Characteristic exile changed its original instruction")
    receipt = item.context.get(RECEIPT)
    if receipt is not None and (not isinstance(receipt, Mapping) or set(receipt) != {"power", "objects"}
            or type(receipt["power"]) is not int or receipt["power"] < 0
            or not isinstance(receipt["objects"], (tuple, list)) or len(receipt["objects"]) > 1):
        raise GameRuleError("Characteristic exile lost its committed result")
    return receipt


def bind_effect(host, item, raw, *, resolve_target):
    phase = raw.get(FIELD)
    if phase == "exile":
        if FrozenMap(raw) != FrozenMap(capturing_effects()[0]):
            raise GameRuleError("Characteristic exile changed its original legal target shape")
        ref = resolve_target(raw["card"])
        return {**raw, "card": ref} if ref is not None else None
    if phase in {"draw", "schedule"}:
        _trusted_spell(host, item.semantic_key)
        receipt = _capture_receipt(item, raw)
        if receipt is None:
            return None
        if phase == "draw":
            return {"op": "draw", "player": item.controller, "count": receipt["power"], "private": True} if receipt["power"] else None
        return {"op": "delayed_trigger", "controller": item.controller,
                "label": "Return the exiled card and discard for its toughness",
                "event": "step.begin", "condition": {"player": item.controller, "step": "upkeep"}, "once": True,
                "stack": {"context": {"dynamic_effects": _upkeep_effects(item.semantic_key, receipt["objects"])}}}
    saved = _original_upkeep(host, item, raw)
    if phase == "return" and FrozenMap(raw) == FrozenMap(saved[0]):
        return raw if raw["objects"] else None
    if phase != "discard" or FrozenMap(raw) != FrozenMap(saved[1]):
        raise GameRuleError("The delayed characteristic return changed an instruction")
    amount = item.context.get(RETURN_RECEIPT, 0)
    if type(amount) is not int or amount < 0:
        raise GameRuleError("The delayed discard lost its committed return amount")
    if not amount:
        return None
    return {"op": "choose_cards_apnap", "actor": item.controller, "players": [item.controller], "zone": "hand",
            "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(), "count": amount,
            "then": "discard", "hidden": True, "prompt": "Choose the required card(s) to discard."}


def apply_return(host, effect, *, actor, reason):
    from ..linked_exile_return import return_linked_exiled_objects

    item = _stack_item(host, effect, actor)
    saved = _original_upkeep(host, item, effect)
    raw = {key: value for key, value in effect.items() if key not in RUNTIME_FIELDS}
    if (FrozenMap(raw) != FrozenMap(saved[0]) or RETURN_RECEIPT in item.context
            or set(raw) != BASE | {"source_key", "objects", "spec"} or len(raw["objects"]) != 1):
        raise GameRuleError("The delayed return must use its one unspent actual exile")
    identity = ExiledObjectIdentity.from_dict(raw["objects"][0])
    clean = {key: value for key, value in effect.items() if key in {"op", "objects", "spec", *RUNTIME_FIELDS} and key != "reason"}
    refs = return_linked_exiled_objects(host, clean, actor=actor, operation="return_linked_exiled_objects", reason=reason)
    live = host.state.cards.get(identity.object_id)
    toughness = 0
    if live is not None and live.zone == "battlefield" and live.ref in refs:
        types, _, _ = host._type_parts(host._effective_card_data(live).get("type_line") or "")
        if "creature" in types:
            toughness = max(0, host._numeric_stat(live.object_id, "toughness"))
    item.context[RETURN_RECEIPT] = toughness
    return refs
