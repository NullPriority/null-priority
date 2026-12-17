"""Paired hand imprint and defined-X copy. No player-selected X."""
from ..util import stable_json

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_state import current_linked_ability_exile
from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement.immutable import thaw_value

CAP = "zone.exile.linked_hand_token_copy"
REQ = (CAP, "zone.exile.linked_ability_pair", "zone.change.destination_replacement",
       "trigger.event.normalized_zone_change", "token.creation.fixed_copy")
FIELD = "imprint_token_pair"
KINDS = {"choose_artifact_imprint": "artifact", "choose_creature_imprint": "creature"}
ENTRIES = {"when this artifact enters, you may exile an artifact card from your hand.": "choose_artifact_imprint",
           "when this artifact enters, you may exile a creature card from your hand.": "choose_creature_imprint"}
RESULT = "create a token that's a copy of the exiled card. x is the mana value of that card."


def instruction(op, pair, actor="$controller"):
    validate_linked_ability_binding(pair)
    if op == "create_token":
        return {"op": op, FIELD: pair, "controller": actor, "quantity": 1}
    if op not in KINDS:
        raise ValueError("Unknown imprint")
    return {"op": op, FIELD: pair, "player": actor, "schema_version": 1}


def pair_of(effect, actor="$controller"):
    pair = effect.get(FIELD)
    if thaw_value(effect) != instruction(effect.get("op"), pair, actor):
        raise ValueError("Changed imprint pair")
    return pair


def defined_price(ability):
    return (ability.cost_text == "{X}, {T}" and ability.tap_source and ability.zones == ("battlefield",)
            and ability.effect_text.lower().replace("’", "'") == RESULT and not ability.choices
            and not ability.uncompiled_costs and not ability.sorcery_speed and not ability.mana_ability
            and not ability.activation_conditions and not ability.sacrifice_source and not any(ability.mana.values())
            and not any((ability.discard_source, ability.untap_source, ability.exile_source, ability.mana_cost_options,
                         ability.life_payment, ability.energy_payment, ability.waterbend, ability.random_discard_payment,
                         ability.source_counter_removal_cost, ability.ability_local_mana_reduction, ability.target_schema))
            and ability.loyalty_delta is None)


def requirements(program):
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors
    if CAP not in program.capability_dependencies and not any(FIELD in e or e.get("op") in KINDS for e in program.effects):
        return ()
    if (len(program.effects) != 1 or program.active_zone != "battlefield" or program.target_schema is not None
            or program.event_condition is not None):
        raise ValueError("Invalid imprint program")
    effect, = program.effects
    pair_of(effect)
    if effect["op"] in KINDS:
        if program.event != "permanent.enter.self" or program.handlers or program.cost_schema is not None:
            raise ValueError("Expected original enters ability")
    else:
        if program.event != "activate":
            raise ValueError("Expected activated copy")
        if program.handlers:
            ability, = activated_abilities_from_descriptors(program.handlers)
            from ..compiler.activated_costs import activated_ability_cost
            if (not ability.linked_exile_mana_value or not defined_price(ability)
                    or stable_json(thaw_value(program.cost_schema)) != stable_json(activated_ability_cost(ability))):
                raise ValueError("Expected defined X, tap")
    return REQ


def validate_group(abilities):
    members = [p for p in abilities if requirements(p)]
    if not members:
        return
    # Runtime binding may list activated abilities before triggers.
    members.sort(key=lambda p: p.effects[0]["op"] == "create_token")
    if (len(members) != 2 or members[0].effects[0]["op"] not in KINDS
            or members[1].effects[0]["op"] != "create_token" or not members[1].handlers
            or len({(p.provenance.get("face_id"), pair_of(p.effects[0])) for p in members}) != 1):
        raise ValueError("Missing paired imprint")


def current_price(host, card, ability):
    """Re-read the live, public exile identities for every quote and commit."""
    program = host.semantics.get(host._semantic_key_for_ability(card, ability))
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or program.event != "activate" or not program.handlers or not requirements(program)):
        raise ValueError("Missing trusted imprint binding")
    source = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    linked = current_linked_ability_exile(host, source=source, ability_pair=pair_of(program.effects[0]))
    if not linked:
        raise ValueError("An absent imprint has no mana value")
    total = 0
    for identity in linked:
        model = host.state.cards[identity.object_id]
        if model.face_down:
            raise ValueError("An imprint must be public")
        value = host._effective_card_data(model).get("mana_value")
        if type(value) not in (int, float) or value < 0 or not float(value).is_integer():
            raise ValueError("Expected a whole mana value")
        total += int(value)
    return total


def resolve(host, effect, *, actor, reason):
    from ..effect_runtime.persistent_copy import resolving_persistent_copy_item
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=("activated_ability", "activated_ability_copy"))
    program = host.semantics.get(item.semantic_key)
    if (not item.context.get("currently_resolving") or program is None or program.event != "activate"
            or not host.semantic_program_is_current_trusted(program) or not requirements(program)
            or effect[FIELD] != pair_of(program.effects[0]) or effect.get("controller") != actor
            or effect.get("quantity") != 1):
        raise GameRuleError("Missing original paid token copy")
    source = ContinuousObjectIdentity(item.source_object_id, item.context["source_logical_object_id"])
    linked = current_linked_ability_exile(host, source=source, ability_pair=effect[FIELD])
    for identity in linked:
        card = host.state.cards[identity.object_id]
        if card.face_down:
            raise GameRuleError("Expected public imprint")
        host.create_token(actor, name="", quantity=1, copy_of=card.ref, copy_source_zone="exile",
                          reason=reason, replacement_selections=tuple(effect.get("_replacement_selections", ())))
