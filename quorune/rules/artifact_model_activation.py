"""Authenticated token-model activations."""
from copy import deepcopy
from ..errors import GameRuleError
from ..linked_exile_return_model import ExiledObjectIdentity
from ..replacement.immutable import FrozenMap, thaw_value

FIELD = "artifact_model_activation"
CAP = "token.copy.artifact_model_activation"
REQ = (CAP, "activation.selected_zone_change.fixed", "token.creation.fixed_copy",
       "zone.change.destination_replacement", "target.revalidate_resolution")
PRICE = "{1}{W}{U}{B}, {T}, Sacrifice two artifact tokens, Exile an artifact or creature card from your graveyard"
PAID = "create a token that's a copy of the exiled card, except it's an artifact in addition to its other types. activate only as a sorcery."
TARGET = "create a token that's a copy of up to one target artifact token you control. mill two cards."


def choices():
    from ..activation_cost_choice import CostChoice
    from ..additional_cost_vocabulary import EXILE_ONE_FROM_GRAVEYARD_COST, SACRIFICE_ONE_COST
    from ..object_predicate import ObjectQuerySpec
    tokens = ObjectQuerySpec(zones=("battlefield",), controller="$actor", types_all=("artifact",),
                             token=True, known_to_actor=True)
    grave = ObjectQuerySpec(zones=("graveyard",), owner="$actor", types_any=("artifact", "creature"), known_to_actor=True)
    return (CostChoice(SACRIFICE_ONE_COST, count=2, predicate=FrozenMap(tokens.to_dict())),
            CostChoice(EXILE_ONE_FROM_GRAVEYARD_COST, zone="graveyard", predicate=FrozenMap(grave.to_dict())))


def kind(ability):
    if not ability.tap_source or ability.zones != ("battlefield",) or ability.mana_ability:
        return None
    text = ability.effect_text.lower().replace("’", "'")
    if ability.cost_text == PRICE and text in (PAID, PAID.split(" activate only")[0]) and ability.sorcery_speed:
        return "paid"
    if ability.cost_text == "{2}, {T}" and text == TARGET and not ability.sorcery_speed:
        return "target"


def schema(mode):
    from ..compiler.direct_target import DirectPermanentTargetSpec
    if mode == "target":
        target = DirectPermanentTargetSpec(types_any=("artifact",), controller_relation="you", token=True).to_target_schema()
        target.pop("count")
        return {**target, "up_to": 1}


def instruction(mode):
    return {"op": "create_token", "controller": "$controller", "quantity": 1, FIELD: mode}


def requirements(program):
    if not any(FIELD in e for e in program.effects):
        return ()
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors
    mode = program.effects[0].get(FIELD)
    if (mode not in ("target", "paid") or program.event != "activate" or program.active_zone != "battlefield"
            or tuple(map(thaw_value, program.effects)) != (instruction(mode),)
            or thaw_value(program.target_schema) != schema(mode)):
        raise ValueError("Changed artifact model")
    if program.handlers:
        ability, = activated_abilities_from_descriptors(program.handlers)
        from ..compiler.activated_costs import activated_ability_cost
        from ..util import stable_json, mana_cost_to_vector
        expected, _ = mana_cost_to_vector(PRICE if mode == "paid" else "{2}, {T}")
        if (kind(ability) != mode or ability.choices != (choices() if mode == "paid" else ())
                or not ability.compiled_cost or dict(ability.mana) != expected
                or thaw_value(ability.target_schema) != schema(mode)
                or stable_json(thaw_value(program.cost_schema)) != stable_json(activated_ability_cost(ability))):
            raise ValueError("Invalid copy payment")
    return REQ


def payment_groups(refs):
    if (not isinstance(refs, (list, tuple)) or len(refs) != 3
            or any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != 3):
        raise GameRuleError("Choose two distinct artifact tokens followed by a graveyard card")
    return refs[:2], refs[2:]


def pay(host, actor, source, ability, response):
    from .activation_costs import prepare_selected_zone_change_cost
    from .activation_zone_change_costs import counted_activation_replacement_selections
    from ..zone_trigger_events import cost_transition_kind

    if ability.choices != choices() or "cost_cards" in response and "cost_objects" in response:
        raise GameRuleError("Expected a single bound artifact-copy payment")
    refs = response.get("cost_objects", response.get("cost_cards"))
    changes, transitions = [], {}
    for choice, group in zip(ability.choices, payment_groups(refs), strict=True):
        cost = choice.fixed_zone_change_cost()
        cards = prepare_selected_zone_change_cost(host, actor=actor, cost=cost, refs=group,
                                                   activation_source_ref=source.ref)
        for card in cards:
            changes.append((card.object_id, cost.destination_zone))
            transitions[card.object_id] = cost_transition_kind(cost.log_kind)
    selections = counted_activation_replacement_selections(response, tuple(refs))
    host._move_cards_simultaneously(tuple(changes), reason="activated ability cost",
                                    transition_kinds=transitions, replacement_selections=selections)
    return [object_id for object_id, _ in changes]


def payment_replay_ref(rows, refs, object_ref, origin, destination):
    from collections.abc import Mapping
    from ..util import stable_json
    try:
        groups = payment_groups(refs)
    except GameRuleError:
        return None
    matched = None
    for row, choice, group in zip(rows, choices(), groups, strict=True):
        if not isinstance(row, Mapping):
            return None
        descriptor = dict(thaw_value(row))
        legal = descriptor.pop("legal_refs", None)
        if (stable_json(descriptor) != stable_json(choice.compact())
                or not isinstance(legal, list) or any(ref not in legal for ref in group)):
            return None
        cost = choice.fixed_zone_change_cost()
        if object_ref in group and (origin, destination) == (cost.origin_zone, cost.destination_zone):
            matched = object_ref
    return matched


def receipt(host, paid):
    if len(paid) != 3 or len(set(paid)) != 3:
        raise GameRuleError("Expected two distinct sacrifices and one exile")
    card = host.state.cards[paid[2]]
    if card.zone != "exile" or not card.is_card_object or card.face_down:
        raise GameRuleError("Missing paid exile")
    return FIELD, ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id).to_dict()


def resolve(host, effect, *, actor, reason):
    from ..effect_runtime.persistent_copy import resolving_persistent_copy_item
    from ..effect_runtime.zones_and_attachments import _apply_mill
    from ..token_creation import token_copy_snapshot
    from ..token_copy_recipes import apply_copy_exception, TokenCopyExceptionSpec
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=("activated_ability", "activated_ability_copy"))
    program = host.semantics.get(item.semantic_key)
    if (not item.context.get("currently_resolving") or program is None
            or not host.semantic_program_is_current_trusted(program) or not requirements(program)
            or effect[FIELD] != program.effects[0][FIELD] or effect.get("controller") != actor
            or effect.get("quantity") != 1):
        raise GameRuleError("Changed artifact copy activation")
    selections = tuple(effect.get("_replacement_selections", ()))
    if effect[FIELD] == "target":
        if item.targets:
            if not item.context.get("targets_revalidated") or len(item.targets) != 1 or not item.targets[0]:
                raise GameRuleError("Expected one legal token")
            model = host._resolve_object(actor, item.targets[0], zones={"battlefield"}, controlled_only=True)
            if not model.is_token or "artifact" not in host._type_parts(host._effective_card_data(model)["type_line"])[0]:
                raise GameRuleError("Expected controlled artifact token")
            host.create_token(actor, name="", quantity=1, copy_of=model.ref, reason=reason, replacement_selections=selections)
        return _apply_mill(host, {"op": "mill", "player": actor, "count": 2, "_runtime_source": effect["_runtime_source"]},
                           actor=actor, operation="mill", reason=reason)
    identity = ExiledObjectIdentity.from_dict(item.context[FIELD])
    model = host.state.cards.get(identity.object_id)
    if not identity.matches_exiled_card(model) or model.face_down:
        return
    snapshot = deepcopy(token_copy_snapshot(host, model))
    snapshot["characteristics"] = apply_copy_exception(snapshot["characteristics"],
        TokenCopyExceptionSpec(add_card_types=("artifact",)))
    snapshot["annotations"]["copy_overrides"] = deepcopy(snapshot["characteristics"])
    return host.create_token(actor, name="", quantity=1, copy_of=model.ref, copy_source_zone="exile",
                             copy_snapshot=snapshot, reason=reason, replacement_selections=selections)
