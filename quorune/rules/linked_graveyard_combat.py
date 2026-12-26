"""A single tap ability and its Station-scoped combat damage payoff (CR 607.2a)."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX, LinkedExileReturnSpec
from ..replacement.immutable import immutable_fingerprint
from .dependency_validators import has_plain_battlefield_event
from .influence import opponents_for
from .linked_death_upkeep import SOURCE_COMBAT_DAMAGE

ACTIVATION = "activation.linked_graveyard_exile_each_opponent_and_optional_self"
RETURN = "trigger.combat_damage.linked_exile_return_owned_creatures"
ACTIVATION_TEMPLATE = "linked-graveyard-exile-each-opponent-optional-self-v2"
RETURN_TEMPLATE = "linked-graveyard-return-owned-creatures-v2"
LINE = "{T}: Each opponent exiles a card from their graveyard. You may exile a card from your graveyard."
FIELD = "linked_graveyard_combat"
CHOICE = "choose_linked_graveyard_exile"
SYMBOL = "continuous.characteristics.station_symbols"
COMMON = ("zone.exile.linked_ability_pair", "zone.change.destination_replacement")
ACTIVATION_DEPS = (ACTIVATION, "card.exile.public_graveyard", "activation.tap_untap_cost.haste", *COMMON)
RETURN_DEPS = (
    RETURN, ACTIVATION, "zone.linked_exile_return.fixed", "zone.reanimate.fixed_target_set",
    "trigger.event.normalized_public_action", "trigger.event.normalized_damage", "trigger.effect.fixed_event",
    "trigger.placement.apnap", SYMBOL, *COMMON,
)


def legacy_owners(registry, dependencies):
    """The previous exact wire could not lower either operation."""
    return tuple(owner for owner in (ACTIVATION, RETURN) if owner in dependencies
                 and (registry.capability(owner) or {}).get("version") != 2)


COMPANION = "graveyard_return_key"
_STATION = "ordinary-station-activation-v1"
_FLYING = "printed-keyword-list-v1"
_SCOPE = "station-symbol-scopes-v1"
_PRINTED_SLOTS = {
    ACTIVATION_TEMPLATE: ("activated_ability", 1),
    _STATION: ("activated_ability", 2),
    _FLYING: ("keyword_ability", 3),
    _SCOPE: ("static_ability", 3),
    RETURN_TEMPLATE: ("triggered_ability", 4),
}


def _source_part(value):
    return type(value) is str and bool(value.strip()) and value == value.strip() and len(value.split(":")) == 1


def _slot(template, face, line):
    from ..compiler.generated_program_identity import generated_ability_id

    if not _source_part(face) or template not in _PRINTED_SLOTS:
        raise ValueError("Missing linked source face or printed role")
    kind, position = _PRINTED_SLOTS[template]
    if type(line) is not int or line != position:
        raise ValueError("Linked program moved outside its printed slot")
    node = f"{face}:station-symbol-scope" if template == _SCOPE else f"{face}:n{line}"
    return generated_ability_id(kind=kind, face_id=face, line=line, node_id=node,
                                static_declaration=template in (_FLYING, _SCOPE))


def _printed_source(program):
    provenance = program.provenance
    span = provenance.get("source_span")
    face = provenance.get("face_id")
    template = provenance.get("template_id")
    if (not _source_part(program.oracle_id) or not isinstance(span, Mapping)
            or any(type(span.get(key)) is not int for key in ("start", "end", "line"))
            or span["start"] < 0 or span["end"] <= span["start"]
            or provenance.get("granted_only") or "components" in provenance):
        raise ValueError("Invalid linked source provenance")
    role = _slot(template, face, span["line"])
    if not role or program.ability_id != role or program.key != f"{program.oracle_id}:{role}":
        raise ValueError("Linked program does not match its printed source slot")
    return face, template


def return_key(oracle_id, face, line):
    return f"{oracle_id}:{_slot(RETURN_TEMPLATE, face, line)}"


def choice_binding(activation_key, trigger_key):
    """The activation key is unqualified. Its compiled trigger carries the matching face."""
    parts = trigger_key.split(":") if type(trigger_key) is str else ()
    if len(parts) != 4:
        raise ValueError("Missing linked return program")
    oracle_id, _, face, _ = parts
    activation = _slot(ACTIVATION_TEMPLATE, face, _PRINTED_SLOTS[ACTIVATION_TEMPLATE][1])
    if (activation_key != f"{oracle_id}:{activation}"
            or trigger_key != return_key(oracle_id, face, _PRINTED_SLOTS[RETURN_TEMPLATE][1])):
        raise ValueError("Changed activation or linked return program")
    return binding(oracle_id, face=face)


def binding(oracle_id, *, face):
    if not _source_part(oracle_id) or not _source_part(face):
        raise ValueError("A linked activation must retain its source and face")
    identity = (oracle_id, face, ACTIVATION_TEMPLATE, RETURN_TEMPLATE)
    return LINKED_ABILITY_BINDING_PREFIX + immutable_fingerprint(identity)[:24]


def instruction(pair, phase):
    if phase not in ("opponents", "self", "return"):
        raise ValueError("Unknown linked graveyard phase")
    return {"op": "move_if_in_zone" if phase == "return" else CHOICE,
            FIELD: phase, "schema_version": 1, "binding_id": pair}


def choice_instruction(pair, trigger_key, phase):
    return {**instruction(pair, phase), COMPANION: trigger_key}


def activation_effects(pair, trigger_key):
    return tuple(choice_instruction(pair, trigger_key, phase) for phase in ("opponents", "self"))


def registered_choice():
    from ..semantic_choices.defaults import default_semantic_choice_registry
    from ..semantic_choices.linked_graveyard_exile import LinkedGraveyardExileChoiceHandler

    handler = default_semantic_choice_registry().handler_for_operation(CHOICE)
    if (type(handler) is not LinkedGraveyardExileChoiceHandler or handler != LinkedGraveyardExileChoiceHandler() or type(handler.schema_version) is not int
            or not callable(handler.prepare) or not callable(handler.complete)):
        raise ValueError("Missing linked graveyard choice owner")
    return handler


def _validate_activation(program):
    from ..compiler.activated_costs import activated_ability_cost, plain_tap_activation_price_is_closed
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if (program.event != "activate" or program.event_condition is not None or len(program.handlers) != 1
            or not plain_tap_activation_price_is_closed(program.cost_schema)):
        raise ValueError("The graveyard activation costs only a tap")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (program.ability_id != f"ability:{ability.ability_id}" or type(ability.line_index) is not int
            or ability.line_index + 1 != program.provenance["source_span"]["line"] or ability.oracle_line != LINE
            or ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
            or ability.effect_text != LINE.split(": ", 1)[1] or not ability.compiled_cost or ability.target_schema
            or ability.activation_limit or ability.activation_conditions or ability.sorcery_speed or ability.mana_ability
            or not plain_tap_activation_price_is_closed(activated_ability_cost(ability))):
        raise ValueError("The linked activation lost its original catalog or price")
    registered_choice()


def _claimed(program):
    if (ACTIVATION in program.capability_dependencies or RETURN in program.capability_dependencies
            or program.provenance.get("template_id") in (ACTIVATION_TEMPLATE, RETURN_TEMPLATE)):
        return True
    from .effect_shape_walkers import nested_effects

    return any(FIELD in effect or effect.get("op") == CHOICE
               for effect in nested_effects((program.effects, program.handlers, program.target_schema)))


def dependencies(program):
    if not _claimed(program):
        return ()
    face, template = _printed_source(program)
    pair = binding(program.oracle_id, face=face)
    activation = template == ACTIVATION_TEMPLATE
    trigger_key = return_key(program.oracle_id, face, _PRINTED_SLOTS[RETURN_TEMPLATE][1])
    expected = activation_effects(pair, trigger_key) if activation else (instruction(pair, "return"),)
    if (template not in (ACTIVATION_TEMPLATE, RETURN_TEMPLATE)
            or program.active_zone != "battlefield" or program.trigger_limit is not None
            or program.target_schema is not None
            or immutable_fingerprint(program.effects) != immutable_fingerprint(expected)):
        raise ValueError("Linked graveyard ability requires its exact printed pair and closed scope")
    if activation:
        _validate_activation(program)
        return ACTIVATION_DEPS
    if (not has_plain_battlefield_event(program, "damage.dealt", SOURCE_COMBAT_DAMAGE)
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(SOURCE_COMBAT_DAMAGE)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Combat return requires current source combat damage to a player")
    return RETURN_DEPS


def _validate_station(abilities, oracle_id):
    slots = {}
    for program in abilities:
        _, template = _printed_source(program)
        if template in slots or program.oracle_id != oracle_id:
            raise ValueError("Foreign or duplicate Station member")
        slots[template] = program
    if slots.keys() != _PRINTED_SLOTS.keys():
        raise ValueError("Incomplete Station pair")
    activation, trigger = slots[ACTIVATION_TEMPLATE], slots[RETURN_TEMPLATE]
    if dependencies(activation) != ACTIVATION_DEPS or dependencies(trigger) != RETURN_DEPS:
        raise ValueError("Missing source branch")
    for field in ("face_id", "source_oracle_hash", "source_rulings_hash", "semantic_hash"):
        value = trigger.provenance.get(field)
        if type(value) is not str or not value or any(p.provenance.get(field) != value for p in abilities):
            raise ValueError("Linked Station abilities must come from the same printed face")
    if any(effect.get(COMPANION) != trigger.key for effect in activation.effects):
        raise ValueError("The activation does not reference its actual combat trigger")
    station, flying, scope = slots[_STATION], slots[_FLYING], slots[_SCOPE]
    if (station.provenance.get("template_id") != "ordinary-station-activation-v1"
            or "counter.producer.station" not in station.capability_dependencies
            or "combat.block.flying" not in flying.capability_dependencies or "flying" not in flying.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in flying.coverage or SYMBOL not in flying.capability_dependencies
            or SYMBOL not in scope.capability_dependencies or len(scope.handlers) != 2):
        raise ValueError("Missing Station or printed flying")
    keys = sorted((flying.key, trigger.key))
    symbols, fragment = scope.handlers
    expected_symbol = {"keywords": ["flying"], "minimum": 8, "power": 3, "toughness": 5, "semantic_keys": keys}
    value = fragment["fragment"]["value"]
    if (immutable_fingerprint(symbols["symbols"]) != immutable_fingerprint([expected_symbol])
            or value["parent_semantic_key"] != scope.key or tuple(value["child_semantic_keys"]) != tuple(keys)
            or tuple(value["keywords"]) != ("flying",)):
        raise ValueError("Station must scope both printed abilities at eight")


def pair_blockers(abilities):
    try:
        for ability in abilities:
            if _claimed(ability):
                _validate_station(abilities, ability.oracle_id)
                break
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        return (f"runtime_linked_graveyard_station:invalid:{exc}",)
    return ()


def public_card(card):
    return {"owner": card.owner, "ref": card.ref, "object_id": card.object_id,
            "logical_object_id": card.logical_object_id}


def eligible_groups(phase, controller, active_order, teams, cards):
    seats = (controller,) if phase == "self" else opponents_for(active_order, controller, teams)
    return tuple((seat, candidates) for seat in seats
                 if (candidates := tuple(sorted((public_card(row) for row in cards if row.owner == seat),
                                                key=lambda row: row["ref"]))))


def _checked_batch(host, item, effect, source, pair, phase):
    from ..team import TeamLedger

    cards = tuple(card for card in host.state.cards.values() if card.zone == "graveyard" and card.is_card_object)
    groups = eligible_groups(phase, item.controller, tuple(host.apnap_order()),
                             TeamLedger.read(host.state).opposition_groups(tuple(host.seats)), cards)
    picks = effect.get("selected")
    if (not groups or not isinstance(picks, (tuple, list)) or len(groups) != len(picks)
            or any(pick not in rows for pick, (_, rows) in zip(picks, groups))):
        raise GameRuleError("Stale or incomplete graveyard selection")
    expected = move_instruction(pair, phase, item.ref, source.object_id, source.logical_object_id, groups, picks)
    _require_move(effect, expected)
    return tuple(host.state.cards[pick["object_id"]] for pick in picks)


def move_instruction(pair, phase, stack, object_id, logical_id, groups, picks):
    receipt = {"stack": stack, "source": [object_id, logical_id], "groups": groups,
               "selected": picks, "pair": pair, "phase": phase}
    return {**instruction(pair, phase), "op": "move_if_in_zone", "selected": picks,
            "receipt": immutable_fingerprint(receipt)}


def _require_move(effect, expected):
    literal = {key: value for key, value in effect.items()
               if key not in {"_runtime_source", "_replacement_selections", "_aura_target_refs"}}
    if immutable_fingerprint(literal) != immutable_fingerprint(expected):
        raise GameRuleError("Changed linked graveyard movement or receipt")


def _return_owned(host, item, effect, source, pair, reason):
    from ..linked_ability_exile_state import current_linked_ability_exile
    from ..linked_exile_return import return_linked_exiled_objects

    _require_move(effect, instruction(pair, "return"))
    if (item.context.get("event") != "damage.dealt" or item.context.get("combat") is not True
            or item.context.get("target_kind") != "player"):
        raise GameRuleError("Linked return requires combat damage to a player")
    # Use the combat occurrence, even if the original permanent changed
    # controllers, lost its Station abilities or left the battlefield.
    damage = item.context
    if (type(damage.get("card")) is not str or not damage["card"]
            or damage["card"] != damage.get("source")
            or damage.get("source_object_id") != source.object_id
            or damage.get("source_identity_key") != f"{source.logical_object_id}|battlefield"):
        raise GameRuleError("Linked return lost its original combat damage source")
    selected = []
    for identity in current_linked_ability_exile(host, source=source, ability_pair=pair):
        card = host.state.cards[identity.object_id]
        if (card.owner == item.controller and not card.face_down and card.is_card_object
                and "creature" in host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]):
            selected.append(identity.to_dict())
    if not selected:
        return []
    operation = "return_linked_exiled_objects"
    return return_linked_exiled_objects(host, {
        "op": operation, "objects": selected, "spec": LinkedExileReturnSpec(tapped=False).to_dict(),
        **{key: effect[key] for key in ("_replacement_selections", "_aura_target_refs") if key in effect},
    }, actor=item.controller, operation=operation, reason=reason)


def apply_linked_graveyard_combat(host, effect, *, actor, reason):
    from ..linked_ability_exile_state import exile_batch_for_linked_ability

    item = host.state.stack[-1] if host.state.stack else None
    phase = effect.get(FIELD)
    kind = "triggered_ability" if phase == "return" else "activated_ability"
    if (phase not in ("opponents", "self", "return") or item is None or item.controller != actor
            or item.kind not in (kind, kind + "_copy") or item.context.get("currently_resolving") is not True):
        raise GameRuleError("Missing resolving linked ability")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Missing trusted source program")
    try:
        pair = binding(program.oracle_id, face=program.provenance.get("face_id"))
        source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
        required = RETURN_DEPS if phase == "return" else ACTIVATION_DEPS
        if dependencies(program) != required or not set(required).issubset(program.capability_dependencies):
            raise ValueError("Unpaired graveyard movement")
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    origin = effect.get("_runtime_source")
    if (not origin or origin.get("stack_ref") != item.ref or origin.get("object_id") != source.object_id
            or origin.get("logical_object_id") != source.logical_object_id):
        raise GameRuleError("Linked movement source receipt changed")
    if phase == "return":
        return _return_owned(host, item, effect, source, pair, reason)
    cards = _checked_batch(host, item, effect, source, pair, phase)
    return exile_batch_for_linked_ability(
        host, cards=cards, source=source, ability_pair=pair, reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
