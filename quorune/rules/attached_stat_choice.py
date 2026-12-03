"""One resolving Aura ability chooses a fixed stat pair for its enchanted object."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from ..attachment_references import ATTACHMENT_INFORMATION_CAPABILITY, AttachmentReferenceKind, AttachmentReferenceSpec
from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector
from .effect_shape_walkers import contains_nested_key


FIELD = "attached_stat_choice"
RECIPIENT_FIELD = "_attached_stat_recipient"
MECHANIC = "enchanted-fixed-stat-choice"
CAPABILITY = "continuous.resolution.enchanted_stat_choice"
TEMPLATE = "enchanted-fixed-stat-choice-v1"
CHOICES = ("first", "second")
PROMPT = "Choose a power and toughness adjustment."
REFERENCE = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "permanent", schema_version=2)
STAT_MECHANIC = "cr-611-continuous-effects"
_COST_FLAGS = ("tap_source", "untap_source", "discard_source", "sacrifice_source", "exile_source")
_COST_AMOUNTS = ("life_payment", "energy_payment")
_FIXED_MANA = re.compile(r"(?:\{(?:[0-9]+|[WUBRGC])\})+")


@dataclass(frozen=True, slots=True)
class AttachedStatChoice:
    stat_pairs: tuple[tuple[int, int], tuple[int, int]]

    def __post_init__(self):
        pairs = self.stat_pairs
        if (not isinstance(pairs, tuple) or len(pairs) != 2
                or any(not isinstance(pair, tuple) or len(pair) != 2
                       or any(type(value) is not int or abs(value) > 99 for value in pair)
                       or not any(pair) for pair in pairs) or pairs[0] == pairs[1]):
            raise ValueError("An enchanted stat choice requires two distinct fixed stat adjustments")

    def to_instruction(self):
        return {"op": "choose_option", "player": "$controller", "card": REFERENCE.to_dict(),
                FIELD: {"schema_version": 1, "stat_pairs": [list(pair) for pair in self.stat_pairs]}}

    @classmethod
    def from_instruction(cls, effect, *, resolved=False):
        if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", "card", FIELD}
                or effect["op"] != "choose_option"):
            raise ValueError("An enchanted stat choice has a closed targetless instruction")
        value = effect[FIELD]
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "stat_pairs"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1
                or not isinstance(value["stat_pairs"], (tuple, list))
                or any(not isinstance(pair, (tuple, list)) for pair in value["stat_pairs"])):
            raise ValueError("The enchanted stat choice version or pair array is malformed")
        card = effect["card"]
        if resolved:
            if (type(effect["player"]) is not str or not effect["player"]
                    or (card is not None and (type(card) is not str or not card))):
                raise ValueError("The enchanted stat choice lost its resolved controller or bearer")
        elif (effect["player"] != "$controller" or not isinstance(card, Mapping)
                or AttachmentReferenceSpec.from_dict(card) != REFERENCE):
            raise ValueError("An enchanted stat choice requires its versioned enchanted reference")
        return cls(tuple(tuple(pair) for pair in value["stat_pairs"]))

    def options(self):
        return tuple({"id": key, "label": f"{power:+}/{toughness:+}"}
                     for key, (power, toughness) in zip(CHOICES, self.stat_pairs))

    def result(self, choice, card):
        power, toughness = self.stat_pairs[CHOICES.index(choice)]
        return {"op": "modify_stats_until_end_of_turn", "card": card, "power": power, "toughness": toughness}


def _ordinary_mana_cost(cost):
    if not isinstance(cost, Mapping) or type(cost.get("text")) is not str or _FIXED_MANA.fullmatch(cost["text"]) is None:
        return False
    mana, unsupported = mana_cost_to_vector(cost["text"])
    expected = {"text": cost["text"], "mana": mana, "loyalty_delta": None, "complex_symbols": [],
                "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
                **dict.fromkeys(_COST_FLAGS, False), **dict.fromkeys(_COST_AMOUNTS, 0)}
    return (not unsupported and thaw_value(cost) == expected
            and all(type(value) is int for value in cost["mana"].values())
            and all(type(cost[key]) is bool for key in _COST_FLAGS)
            and all(type(cost[key]) is int for key in _COST_AMOUNTS))


def attached_stat_choice_capabilities(effects, target_schema, mechanics, cost_schema):
    if target_schema is not None or len(effects) != 1 or not {MECHANIC, STAT_MECHANIC} <= set(mechanics):
        return ()
    from .fixed_resolution_characteristic_shapes import fixed_attached_stat_node_capabilities

    try:
        choice = AttachedStatChoice.from_instruction(effects[0])
        if not _ordinary_mana_cost(cost_schema):
            return ()
        dependencies = tuple(fixed_attached_stat_node_capabilities(
            effects=(choice.result(key, REFERENCE.to_dict()),), target_schema=None, mechanic_ids=mechanics,
        ) for key in CHOICES)
    except (TypeError, ValueError):
        return ()
    return tuple(sorted({CAPABILITY, ATTACHMENT_INFORMATION_CAPABILITY, *dependencies[0], *dependencies[1]})) if all(dependencies) else ()


def _catalog_is_closed(program):
    if not program.handlers:
        return True
    if len(program.handlers) != 1:
        return False
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    return (ability.builtin_semantic_key == program.key and ability.zones == ("battlefield",)
            and not ability.mana_ability and not ability.sorcery_speed and not ability.activation_conditions
            and ability.activation_limit is None and ability.target_schema is None
            and FrozenMap(activated_ability_cost(ability)) == FrozenMap(program.cost_schema))


def attached_stat_choice_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies and MECHANIC not in program.coverage
            and not contains_nested_key((*program.effects, *program.handlers), FIELD)):
        return ()
    required = attached_stat_choice_capabilities(program.effects, program.target_schema, program.coverage, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or not program.ability_id.startswith("ability:") or program.event_condition is not None
            or program.trigger_limit is not None or program.destination is not None or program.requires_arbiter
            or not _catalog_is_closed(program)):
        raise ValueError("The enchanted stat choice requires one original fixed-mana battlefield activation")
    return required


def _require_choice_stack(query, stack_ref, program_id, actor, controller):
    stack = query.stack_object(stack_ref)
    if (stack is None or stack.kind != "activated_ability" or stack.semantic_key != program_id
            or not actor or actor != controller or actor != stack.controller or actor not in query.active_seats
            or stack.targets or stack.modes):
        raise ValueError("The original resolving activation controller must choose the adjustment")


def _recipient_identity(query, ref):
    target = query.object(ref, zones=("battlefield",)) if ref is not None else None
    if target is None or target.phased_out or target.ref != ref:
        return None
    return ContinuousObjectIdentity(target.object_id, target.logical_object_id)


def prepare_attached_stat_choice(effect, context):
    from ..semantic_choices.model import AutoContinue, ScalarChoice, SemanticChoicePreparation, SemanticChoiceRequest

    choice = AttachedStatChoice.from_instruction(effect, resolved=True)
    _require_choice_stack(context.query, context.stack_ref, context.semantic_program_id, context.actor, context.stack_controller)
    if effect["player"] != context.actor:
        raise ValueError("The enchanted stat choice lost its original resolving controller")
    recipient = _recipient_identity(context.query, effect["card"])
    if recipient is None:
        return SemanticChoicePreparation(
            request=None, continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue("The original enchanted permanent is unavailable"),
        )
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt=PROMPT, choice=ScalarChoice(field_name="choice", legal_values=CHOICES),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": "choose_option", "options": choice.options()}),
        ),
        continuation_effect=FrozenMap({**effect, RECIPIENT_FIELD: recipient.to_dict(), "_choice_actor": context.actor,
                                       "_legal_values": CHOICES, "_stack_label": context.stack_label}),
    )


def complete_attached_stat_choice(continuation, response, query):
    from ..semantic_choices.model import SemanticChoiceCompletion
    from ..semantic_runtime.intents import RecordChoiceIntent

    effect = dict(continuation.effect)
    required = {RECIPIENT_FIELD, "_choice_actor", "_legal_values", "_stack_label"}
    if not required <= set(effect):
        raise ValueError("The enchanted stat choice lost its continuation facts")
    identity = ContinuousObjectIdentity.from_dict(effect.pop(RECIPIENT_FIELD))
    actor = effect.pop("_choice_actor")
    legal_values = effect.pop("_legal_values")
    label = effect.pop("_stack_label")
    choice = AttachedStatChoice.from_instruction(effect, resolved=True)
    frame = continuation.semantic_frame
    _require_choice_stack(query, continuation.stack_ref, frame.semantic_program_id, actor, frame.controller)
    fields = {"action", "action_id", "reason", "choice_schema", "label", "choice"}
    selected = response.get("choice")
    if (frame.stack_object != continuation.stack_ref or effect["player"] != actor or effect["card"] is None
            or legal_values != CHOICES or type(label) is not str or set(response) - fields
            or type(selected) is not str or selected not in CHOICES):
        raise ValueError("Choose one of the two original stat adjustments")
    row_identity = _recipient_identity(query, effect["card"])
    result = () if row_identity != identity else (FrozenMap(choice.result(selected, effect["card"])),)
    noticed = RecordChoiceIntent(actor=actor, event_code="semantic.option.chosen",
        message=f"{actor} chose {selected} for {label}.",
        details=FrozenMap({"stack": continuation.stack_ref, "choice": selected}))
    return SemanticChoiceCompletion(intents=(noticed,), prepend_effects=result)
