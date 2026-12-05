"""Read the live public exile targets of a linked copy ability."""

from __future__ import annotations

from collections.abc import Mapping

from ..activation_x import ANNOUNCED_ACTIVATION_X_CAPABILITY
from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..granted_activation_model import GrantedActivatedAbilitySpec
from ..linked_ability_exile_model import LINKED_EXILE_COPY_TARGET_PREDICATE, LinkedAbilityExile
from ..linked_ability_exile_state import current_linked_ability_exile
from ..linked_exile_return_model import ExiledObjectIdentity
from ..replacement.immutable import FrozenMap


def linked_exile_copy_candidates(
    host, *, source: ContinuousObjectIdentity, ability_pair: str,
) -> tuple[ExiledObjectIdentity, ...]:
    """Use only the current source incarnation and its original linked producer."""
    if not isinstance(source, ContinuousObjectIdentity):
        raise GameRuleError("A linked exile copy requires its source incarnation")
    current = host.state.cards.get(source.object_id)
    if (current is None or current.logical_object_id != source.logical_object_id
            or current.zone != "battlefield" or current.phased_out):
        return ()

    identities = current_linked_ability_exile(host, source=source, ability_pair=ability_pair)
    eligible = []
    for identity in identities:
        card = host.state.cards[identity.object_id]
        if card.face_down or not card.is_card_object:
            continue
        characteristics = host._effective_card_data(card)
        types, _, _ = host._type_parts(str(characteristics.get("type_line") or ""))
        if "creature" in types:
            eligible.append(identity)
    return tuple(eligible)


def capture_linked_exile_copy_target(
    host, *, source: ContinuousObjectIdentity, ability_pair: str, target_ref: str,
) -> LinkedAbilityExile:
    candidates = linked_exile_copy_candidates(host, source=source, ability_pair=ability_pair)
    target = next((identity for identity in candidates if identity.ref == target_ref), None)
    if target is None:
        raise GameRuleError("The selected card is outside the current linked exile")
    return LinkedAbilityExile(source, ability_pair, target)


def current_linked_exile_copy_target(host, captured: LinkedAbilityExile):
    """Resolve an announced target only while its captured link is still live."""
    if not isinstance(captured, LinkedAbilityExile):
        raise GameRuleError("A linked exile copy requires its captured target")
    candidates = linked_exile_copy_candidates(host, source=captured.source, ability_pair=captured.ability_pair)
    if captured.exiled not in candidates:
        return None
    return host.state.cards[captured.exiled.object_id]


def prepare_linked_exile_copy_values(
    host, captured: LinkedAbilityExile, *, retained_ability: GrantedActivatedAbilitySpec,
) -> FrozenMap | None:
    """Detach the chosen creature's values and keep the specific copied activation."""
    from ..ability_fragments import ability_fragment_to_dict
    from ..card_program_faces import selected_face_id
    from ..defined_token_faces import single_face_copy_values
    from ..entry_copy import COPIABLE_FACE_FIELD, COPIABLE_ORACLE_FIELD, copiable_oracle_id
    from ..token_copy_recipes import TokenCopyExceptionSpec, apply_copy_exception

    if not isinstance(retained_ability, GrantedActivatedAbilitySpec):
        raise GameRuleError("A linked exile copy requires its typed retained activation")
    target = current_linked_exile_copy_target(host, captured)
    if target is None:
        return None

    values = single_face_copy_values(host._copyable_characteristics(target))
    values[COPIABLE_ORACLE_FIELD] = copiable_oracle_id(target)
    values[COPIABLE_FACE_FIELD] = selected_face_id(host.card_record(target), target)
    exception = TokenCopyExceptionSpec(
        power=0, toughness=0, add_ability_fragments=(ability_fragment_to_dict(retained_ability),),
    )
    return FrozenMap(apply_copy_exception(values, exception))


def linked_exile_copy_target_schema(ability_pair: str) -> dict:
    """One public creature card exiled by the source's paired entry effect."""
    condition = linked_exile_copy_target_condition({"schema_version": 1, "ability_pair": ability_pair})
    return {
        "zones": ["exile"], "categories": ["card"], "types_any": ["creature"], "count": 1,
        "predicate": LINKED_EXILE_COPY_TARGET_PREDICATE, "resolution_condition": condition,
    }


def linked_exile_copy_target_condition(value: Mapping) -> dict:
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "ability_pair"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or type(value["ability_pair"]) is not str or not value["ability_pair"].strip()
            or value["ability_pair"] != value["ability_pair"].strip()):
        raise ValueError("A linked exile copy target requires its exact paired entry effect")
    return dict(value)


def linked_exile_copy_target_matches(card, *, source_incarnation, ability_pair) -> bool:
    """Evaluate one public target without scanning unrelated exile objects."""
    from ..linked_ability_exile_state import card_has_current_exile_link

    return bool(
        card is not None and card.zone == "exile" and card.is_card_object and not card.face_down
        and card_has_current_exile_link(card, source_incarnation=source_incarnation, ability_pair=ability_pair)
    )


LINKED_EXILE_COPY_VERSION = "linked_exile_copy_version"
LINKED_EXILE_COPY_CAPABILITY = "continuous.resolution.linked_exile_self_copy"
LINKED_EXILE_COPY_PAIR = "entry-exiled-creature-copy"
LINKED_EXILE_COPY_OPERATION = "copy_until_end_of_turn"
LINKED_EXILE_COPY_TEMPLATE = "linked-exile-self-copy-v1"
ANNOUNCED_LINKED_COPY_TEMPLATE = "announced-linked-exile-self-copy-v2"
ANNOUNCED_LINKED_COPY_VERSION = 2
ANNOUNCED_LINKED_COPY_CANDIDATES = "_announced_linked_copy_candidates"
ANNOUNCED_LINKED_COPY_AMOUNT = "_announced_linked_copy_amount"
LINKED_EXILE_COPY_DEPENDENCIES = (
    LINKED_EXILE_COPY_CAPABILITY, "zone.exile.linked_ability_pair", "target.revalidate_resolution",
)
ANNOUNCED_LINKED_COPY_DEPENDENCIES = (
    LINKED_EXILE_COPY_CAPABILITY, "zone.exile.linked_ability_pair", ANNOUNCED_ACTIVATION_X_CAPABILITY,
)


def announced_linked_exile_copy_choice():
    from ..linked_ability_exile_model import OPPOSING_HAND_CREATURE_EXILE_PAIR

    return {"op": "choose_objects", LINKED_EXILE_COPY_VERSION: ANNOUNCED_LINKED_COPY_VERSION,
            "ability_pair": OPPOSING_HAND_CREATURE_EXILE_PAIR}


def uses_announced_linked_exile_copy(effect):
    return is_linked_exile_copy_effect(effect) and effect.get(LINKED_EXILE_COPY_VERSION) == ANNOUNCED_LINKED_COPY_VERSION


def _require_announced_copy_choice(effect):
    if type(effect.get(LINKED_EXILE_COPY_VERSION)) is not int or dict(effect) != announced_linked_exile_copy_choice():
        raise ValueError("The linked copy requires its exact untargeted resolving choice")


def _announced_copy_source(host, item):
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "activated_ability" or item.targets or item.context.get("currently_resolving") is not True
            or type(item.x_value) is not int or item.x_value < 0
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_linked_exile_copy_program(program)
            or not uses_announced_linked_exile_copy(program.effects[0])):
        raise ValueError("The linked copy lost its original trusted paid-X activation")
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        return None
    return ContinuousObjectIdentity(source.object_id, source.logical_object_id)


def _announced_linked_candidates(host, source, ability_pair, amount):
    if source is None:
        return ()
    return tuple(identity for identity in linked_exile_copy_candidates(host, source=source, ability_pair=ability_pair)
                 if host._effective_card_data(host.state.cards[identity.object_id])["mana_value"] == amount)


def bind_announced_linked_exile_copy(host, item, effect):
    _require_announced_copy_choice(effect)
    source = _announced_copy_source(host, item)
    candidates = _announced_linked_candidates(host, source, effect["ability_pair"], item.x_value)
    return {**effect, ANNOUNCED_LINKED_COPY_AMOUNT: item.x_value,
            ANNOUNCED_LINKED_COPY_CANDIDATES: [identity.to_dict() for identity in candidates]}


def announced_linked_copy_choice_snapshot(effect):
    fields = {ANNOUNCED_LINKED_COPY_CANDIDATES, ANNOUNCED_LINKED_COPY_AMOUNT}
    _require_announced_copy_choice({key: value for key, value in effect.items() if key not in fields})
    amount, raw = effect.get(ANNOUNCED_LINKED_COPY_AMOUNT), effect.get(ANNOUNCED_LINKED_COPY_CANDIDATES)
    if type(amount) is not int or amount < 0 or not isinstance(raw, (list, tuple)):
        raise ValueError("The linked copy lost its sealed paid X and eligible exile incarnations")
    identities = tuple(ExiledObjectIdentity.from_dict(value) for value in raw)
    if len({identity.ref for identity in identities}) != len(identities):
        raise ValueError("The linked copy choice requires distinct exile incarnations")
    return amount, identities


def announced_linked_copy_commit(effect, identity, amount):
    return {"op": LINKED_EXILE_COPY_OPERATION, LINKED_EXILE_COPY_VERSION: ANNOUNCED_LINKED_COPY_VERSION,
            "ability_pair": effect["ability_pair"], "source": "$source.zone_object",
            ANNOUNCED_LINKED_COPY_AMOUNT: amount, "selected": identity.to_dict()}


def current_announced_linked_copy_model(host, item, effect):
    source = _announced_copy_source(host, item)
    if (set(effect) - {"_runtime_source", "reason"} != {"op", LINKED_EXILE_COPY_VERSION, "ability_pair", "source",
                                                       ANNOUNCED_LINKED_COPY_AMOUNT, "selected"}
            or effect["op"] != LINKED_EXILE_COPY_OPERATION
            or type(effect[LINKED_EXILE_COPY_VERSION]) is not int
            or effect["ability_pair"] != announced_linked_exile_copy_choice()["ability_pair"]
            or type(effect[ANNOUNCED_LINKED_COPY_AMOUNT]) is not int or effect[ANNOUNCED_LINKED_COPY_AMOUNT] != item.x_value):
        raise ValueError("The selected linked copy changed its serialized activation scope")
    chosen = ExiledObjectIdentity.from_dict(effect["selected"])
    if chosen not in _announced_linked_candidates(host, source, effect["ability_pair"], item.x_value):
        return None
    return host.state.cards[chosen.object_id]


def linked_exile_copy_effect() -> dict:
    return {
        "op": LINKED_EXILE_COPY_OPERATION, LINKED_EXILE_COPY_VERSION: 1,
        "source": "$source.zone_object", "target": "$target.0", "ability_pair": LINKED_EXILE_COPY_PAIR,
    }


def is_linked_exile_copy_effect(effect) -> bool:
    return isinstance(effect, Mapping) and LINKED_EXILE_COPY_VERSION in effect


def validate_linked_exile_copy_effect(effect, *, resolved=False):
    expected = linked_exile_copy_effect()
    if (not is_linked_exile_copy_effect(effect) or type(effect[LINKED_EXILE_COPY_VERSION]) is not int
            or effect[LINKED_EXILE_COPY_VERSION] != 1):
        raise ValueError("A linked exile copy requires its supported version")
    if not resolved:
        if dict(effect) != expected:
            raise ValueError("A linked exile copy has a closed descriptor")
        return
    if (set(effect) - {"_runtime_source", "reason"} != set(expected)
            or any(effect[key] != expected[key] for key in ("op", "ability_pair"))
            or type(effect["target"]) is not str or not effect["target"]
            or (effect["source"] is not None and (type(effect["source"]) is not str or not effect["source"]))):
        raise ValueError("A resolved linked exile copy requires its original source and target")


def linked_exile_copy_node_capabilities(*, effects, target_schema, mechanic_ids):
    from ..replacement.immutable import thaw_value

    if len(effects) != 1:
        return ()
    if uses_announced_linked_exile_copy(effects[0]):
        try:
            _require_announced_copy_choice(effects[0])
        except (TypeError, ValueError):
            return ()
        return ANNOUNCED_LINKED_COPY_DEPENDENCIES if target_schema is None else ()
    if "cr-115-targets" not in mechanic_ids:
        return ()
    try:
        validate_linked_exile_copy_effect(effects[0])
        if thaw_value(target_schema) != linked_exile_copy_target_schema(LINKED_EXILE_COPY_PAIR):
            return ()
    except (ValueError, TypeError):
        return ()
    return LINKED_EXILE_COPY_DEPENDENCIES


def linked_exile_copy_runtime_dependencies(program):
    if not any(is_linked_exile_copy_effect(effect) for effect in program.effects):
        return ()
    required = linked_exile_copy_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=("cr-115-targets",),
    )
    if program.effects and uses_announced_linked_exile_copy(program.effects[0]):
        if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
                or program.event_condition is not None or program.destination is not None
                or not is_announced_linked_copy_price(program.cost_schema)):
            raise ValueError("Announced linked exile copy requires one ordinary untargeted battlefield activation")
        return required
    if (not required or program.event != "activate" or program.active_zone != "battlefield"
            or not _closed_linked_exile_copy_cost(program.cost_schema)):
        raise ValueError("Linked exile copy requires one ordinary two-mana battlefield activation")
    return required


def _closed_linked_exile_copy_cost(cost) -> bool:
    from ..replacement.immutable import thaw_value

    expected = {
        "text": "{2}", "mana": {"GENERIC": 2, **dict.fromkeys("WUBRGC", 0)},
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
    }
    return isinstance(cost, Mapping) and thaw_value(cost) == expected


def is_announced_linked_copy_price(cost) -> bool:
    from ..replacement.immutable import thaw_value

    raw = thaw_value(cost)
    if not isinstance(raw, dict) or raw.get("text") != "{X}" or type(raw.get("announced_x_symbols")) is not int:
        return False
    mana = raw.get("mana")
    if (raw["announced_x_symbols"] != 1 or not isinstance(mana, dict)
            or mana != dict.fromkeys(("GENERIC", *"WUBRGC"), 0)
            or any(type(amount) is not int for amount in mana.values())):
        return False
    if (any(type(raw.get(key)) is not bool for key in
            ("tap_source", "untap_source", "discard_source", "sacrifice_source", "exile_source"))
            or any(type(raw.get(key)) is not int for key in ("life_payment", "energy_payment"))):
        return False
    plain = {**raw, "text": "{2}", "mana": {**mana, "GENERIC": 2}}
    del plain["announced_x_symbols"]
    return _closed_linked_exile_copy_cost(plain)


def is_closed_linked_exile_copy_program(program) -> bool:
    try:
        required = linked_exile_copy_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)
