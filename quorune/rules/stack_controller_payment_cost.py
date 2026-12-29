from __future__ import annotations

"""Closed costs for the existing target-controller payment choice."""

from dataclasses import dataclass
import re
from typing import Any, Mapping
from ..native_rules import native
native_event_target_price = native.native_event_target_price
native_protected_target_stack = native.native_protected_target_stack
native_validate_event_target_price = native.native_validate_event_target_price

from ..characteristic_fragments import (
    CharacteristicQuantityReduction, CharacteristicQuantityScope, CharacteristicQuantitySpec,
    characteristic_quantity_capabilities,
)
from ..public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY
from ..query_effect_amount_model import (
    CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_CAPABILITY, PUBLIC_QUERY_AMOUNT_KIND,
    PublicQueryAmountSpec,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_trigger_events import COUNTER_DESTINATION_FIELD, counter_destination_fields
from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY, SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec,
)


STACK_CONTROLLER_PAYMENT_MECHANIC = "counter-unless-controller-payment"
STACK_CONTROLLER_PAYMENT_CAPABILITY = "stack.counter.controller_payment"
STACK_CONTROLLER_QUANTITY_PAYMENT_CAPABILITY = "stack.counter.controller_quantity_payment"
STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION = 3
STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION = 4
STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION = 5
TARGET_ANNOUNCEMENT_PAYMENT_VERSION = 6
PROTECTED_TARGET_PAYMENT_FIELD = "target_announcement_payment_scope"
STACK_CONTROLLER_FOLLOWUP_PAYMENT_CAPABILITY = "stack.counter.payment_followup"
COUNTER_PAYMENT_FOLLOWUP_FIELD = "counter_payment_followup"
TARGET_SPELL_TAX_MANA_VALUE = FrozenMap({"kind": "counter_payment_target_mana_value", "schema_version": 1})
COUNTER_PAYMENT_ONE_PLUS_PARTY = FrozenMap({"kind": "counter_payment_one_plus_party", "schema_version": 1})
MANA_PAYMENT_KEYS = frozenset({"GENERIC", "W", "U", "B", "R", "G", "C"})
TWICE_CAST_X_PAYMENT = FrozenMap({
    **dict.fromkeys(sorted(MANA_PAYMENT_KEYS), 0),
    "GENERIC": CastXAmountSpec(coefficient=2, schema_version=2).to_dict(),
})
_PAYMENT_FIELDS = frozenset({"op", "schema_version", "stack", "player", "cost"})
_CONTINUATION_METADATA = frozenset({"_choice_actor", "_requirements", "_source_ref",
    "_source_logical_object_id", "_stack_label", "_countering_controller"})
_TARGET_GROUP_ROLE = re.compile(r"\$target_group\.(?:clause_[0-3]|target_[0-9]+)\.0")


def _quantity_operand_capabilities(value: Mapping[str, Any]) -> tuple[str, ...]:
    if value.get("kind") == PUBLIC_QUERY_AMOUNT_KIND:
        amount = PublicQueryAmountSpec.from_dict(value)
        quantity = amount.quantity
        if (amount.schema_version != 1 or amount.coefficient != 1
                or not isinstance(quantity, CharacteristicQuantitySpec) or quantity.schema_version not in {1, 2}
                or quantity.reduction not in {
                    CharacteristicQuantityReduction.OBJECT_COUNT,
                    CharacteristicQuantityReduction.DISTINCT_BASIC_LAND_TYPES,
                    CharacteristicQuantityReduction.DEVOTION,
                }
                or quantity.query is None
                or not (quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
                        or quantity.scope is CharacteristicQuantityScope.ALL_ZONES
                        and quantity.query.zones == ("battlefield",))):
            raise ValueError("Counter payment requires an independent public quantity")
        return (PUBLIC_QUERY_AMOUNT_CAPABILITY, *characteristic_quantity_capabilities(quantity))
    if value.get("kind") == SCALAR_AMOUNT_KIND:
        amount = ScalarEffectAmountSpec.from_dict(value)
        aggregate = amount.aggregate
        if (amount.origin is not ScalarAmountOrigin.PUBLIC_AGGREGATE or amount.coefficient != 1
                or amount.binding_id is not None or aggregate is None
                or (aggregate.characteristic, aggregate.reduction, aggregate.controller_relation)
                != ("power", "maximum", "source_controller") or aggregate.query != CONTROLLED_CREATURES_POWER_QUERY):
            raise ValueError("Counter payment requires the controlled creature power aggregate")
        return (SCALAR_AMOUNT_CAPABILITY, *aggregate.capability_dependencies)
    if value in (TARGET_SPELL_TAX_MANA_VALUE, COUNTER_PAYMENT_ONE_PLUS_PARTY) and type(value.get("schema_version")) is int:
        return ()
    raise ValueError("Unsupported controller payment quantity")


@dataclass(frozen=True, slots=True)
class StackControllerPaymentCost:
    requirements: FrozenMap
    schema_version: int = 2

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {2, STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION}:
            raise ValueError("Controller payment cost version is unsupported")
        if not isinstance(self.requirements, Mapping) or set(self.requirements) != MANA_PAYMENT_KEYS:
            raise ValueError("Controller payment requires one complete ordinary mana vector")
        if self.schema_version == STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION:
            self._validate_quantity_cost()
        else:
            self._validate_fixed_cost()
        object.__setattr__(self, "requirements", FrozenMap(self.requirements))

    def _validate_fixed_cost(self) -> None:
        for color, amount in self.requirements.items():
            if isinstance(amount, Mapping):
                spec = CastXAmountSpec.from_dict(amount)
                if color != "GENERIC" or (spec.coefficient != 1 and self.requirements != TWICE_CAST_X_PAYMENT):
                    raise ValueError("Only announced X or a standalone twice-X price may supply generic payment")
            elif type(amount) is not int or amount < 0:
                raise ValueError("Controller payment amounts must be nonnegative integers")

    def _validate_quantity_cost(self) -> None:
        generic = self.requirements["GENERIC"]
        if not isinstance(generic, Mapping) or any(
            type(self.requirements[color]) is not int or self.requirements[color] != 0
            for color in MANA_PAYMENT_KEYS - {"GENERIC"}
        ):
            raise ValueError("Controller quantity payment requires one typed generic cost")
        _quantity_operand_capabilities(generic)

    @property
    def uses_cast_x(self) -> bool:
        return self.schema_version == 2 and isinstance(self.requirements["GENERIC"], Mapping)

    @property
    def capabilities(self) -> tuple[str, ...]:
        if self.schema_version == STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION:
            return (STACK_CONTROLLER_QUANTITY_PAYMENT_CAPABILITY,
                    *_quantity_operand_capabilities(self.requirements["GENERIC"]))
        return (DECLARED_AMOUNT_CAPABILITY,) if self.uses_cast_x else ()

    def to_dict(self) -> dict[str, Any]:
        return thaw_value(self.requirements)


def _is_payment_effect(effect: Mapping[str, Any]) -> bool:
    return (isinstance(effect, Mapping) and effect.get("op") == "counter_unless_pay"
            and type(effect.get("schema_version")) is int
            and effect["schema_version"] in {
                2, STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION, STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION,
                STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION,
            })


def _payment_fields(effect):
    if effect.get("schema_version") == STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION:
        return _PAYMENT_FIELDS | {COUNTER_DESTINATION_FIELD}
    if effect.get("schema_version") == STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION:
        return _PAYMENT_FIELDS | {COUNTER_PAYMENT_FOLLOWUP_FIELD}
    return _PAYMENT_FIELDS


def counter_payment_followup(effect: Mapping[str, Any]) -> Mapping[str, Any]:
    payload = effect.get(COUNTER_PAYMENT_FOLLOWUP_FIELD)
    if not isinstance(payload, Mapping) or set(payload) != {"when", "effect", "mechanic_ids"}:
        raise ValueError("Counter payment follow-up requires a closed effect and outcome")
    condition, result, mechanics = payload["when"], payload["effect"], payload["mechanic_ids"]
    if (type(condition) is not str or condition not in {"always", "paid"}
            or not isinstance(result, Mapping) or not isinstance(mechanics, (tuple, list))
            or not mechanics or any(type(value) is not str or not value for value in mechanics)
            or len(set(mechanics)) != len(mechanics)):
        raise ValueError("Counter payment follow-up descriptor is malformed")
    allowed = {"life", "damage", "choose_cards_apnap"} if condition == "always" else {"surveil", "create_token"}
    if type(result.get("op")) is not str or result["op"] not in allowed:
        raise ValueError("Counter payment follow-up result is outside its closed family")
    return payload


def _validate_bound_followup(effect, countering_controller):
    payload = counter_payment_followup(effect)
    result = payload["effect"]
    payer = effect["player"]
    operation = result["op"]
    if type(countering_controller) is not str or not countering_controller:
        raise ValueError("Counter payment follow-up requires the resolving controller")
    if operation == "choose_cards_apnap":
        players = result.get("players")
        if (not isinstance(players, (tuple, list)) or tuple(players) != (payer,)
                or result.get("target") != payer or result.get("actor") != countering_controller):
            raise ValueError("Counter payment discard lost its payer and resolving controller")
    elif operation == "damage":
        if result.get("target") != payer:
            raise ValueError("Counter payment damage lost its payer")
    else:
        actor_field = "controller" if operation == "create_token" else "player"
        if result.get(actor_field) != countering_controller:
            raise ValueError("Counter payment follow-up lost its resolving controller")


def bound_counter_payment_followup_effects(effect, *, paid: bool):
    payload = counter_payment_followup(effect)
    if payload["when"] == "paid" and not paid:
        return ()
    return (FrozenMap(payload["effect"]),)


def target_announcement_counter_payment_effect(*, protected=False) -> dict[str, Any]:
    return native_event_target_price(TARGET_ANNOUNCEMENT_PAYMENT_VERSION, sorted(MANA_PAYMENT_KEYS), protected)


def target_announcement_payment_cost(effect: Mapping[str, Any]) -> StackControllerPaymentCost:
    if not isinstance(effect, Mapping) or not isinstance(effect.get("cost"), Mapping):
        raise ValueError("Target announcement payment requires the exact announced stack object and fixed price")
    native_validate_event_target_price(thaw_value(effect), TARGET_ANNOUNCEMENT_PAYMENT_VERSION, sorted(MANA_PAYMENT_KEYS))
    return StackControllerPaymentCost(effect["cost"])


def bind_target_announcement_payment(host, effect, *, resolve, item=None):
    """Use the live controller of the sealed stack object when the trigger resolves."""
    cost = target_announcement_payment_cost(effect)
    ref = resolve(effect["stack"])
    if type(ref) is not str or not ref:
        raise ValueError("Target announcement payment has no sealed stack reference")
    announced_id = None
    if PROTECTED_TARGET_PAYMENT_FIELD in effect:
        from .stack_controller_payment_shapes import stack_controller_payment_scope_dependencies
        from .target_announcements import PROTECTED_TARGET_ANNOUNCEMENT_EVENT

        program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or item.context.get("currently_resolving") is not True or item.targets
                or not set(stack_controller_payment_scope_dependencies(program)) <= set(program.capability_dependencies)
                or thaw_value(program.effects[0]) != thaw_value(effect)):
            raise ValueError("Protected target tax requires its original trusted resolving trigger")
        announced_id = native_protected_target_stack(item.context, item.kind, item.controller,
                                                     PROTECTED_TARGET_ANNOUNCEMENT_EVENT, ref)
    target = next((entry for entry in host.state.stack if entry.ref == ref
                   and (announced_id is None or entry.stack_id == announced_id)), None)
    return {
        "op": "counter_unless_pay",
        "schema_version": 2,
        "stack": target.ref if target is not None else None,
        "player": target.controller if target is not None else None,
        "cost": cost.to_dict(),
    }


def compiled_stack_controller_payment_cost(effect: Mapping[str, Any]) -> StackControllerPaymentCost:
    if not isinstance(effect, Mapping) or set(effect) != _payment_fields(effect):
        raise ValueError("Controller payment effect fields are malformed")
    if not _is_payment_effect(effect):
        raise ValueError("Controller payment effect identity is malformed")
    if effect["stack"] != "$target.0" or effect["player"] != "$target.current_controller.0":
        raise ValueError("Controller payment must refer to its current stack target")
    version = effect["schema_version"]
    if version == STACK_CONTROLLER_DESTINATION_PAYMENT_VERSION:
        counter_destination_fields(effect[COUNTER_DESTINATION_FIELD])
        version = 2
    elif version == STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION:
        counter_payment_followup(effect)
        version = 2
    payment = StackControllerPaymentCost(effect["cost"], version)
    if effect["schema_version"] != 2 and payment.requirements == TWICE_CAST_X_PAYMENT:
        raise ValueError("Twice X requires a plain controller payment without a destination or follow-up")
    return payment


def resolved_stack_controller_payment_cost(
    effect: Mapping[str, Any], *, countering_controller: str | None = None,
) -> dict[str, int]:
    if not isinstance(effect, Mapping):
        raise ValueError("Resolved controller payment fields are malformed")
    fields = _payment_fields(effect)
    if not fields <= set(effect) or set(effect) - fields - _CONTINUATION_METADATA:
        raise ValueError("Resolved controller payment fields are malformed")
    public = {key: effect[key] for key in fields}
    if not _is_payment_effect(public) or public["schema_version"] == STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION:
        raise ValueError("Resolved controller payment identity is malformed")
    if COUNTER_DESTINATION_FIELD in public:
        counter_destination_fields(public[COUNTER_DESTINATION_FIELD])
    if any(type(public[key]) is not str or not public[key] for key in ("stack", "player")):
        raise ValueError("Resolved controller payment requires a stack target and payer")
    if public["schema_version"] == STACK_CONTROLLER_FOLLOWUP_PAYMENT_VERSION:
        _validate_bound_followup(public, countering_controller)
    if not isinstance(public["cost"], Mapping):
        raise ValueError("Resolved controller payment cost must be a vector")
    payment = StackControllerPaymentCost(FrozenMap(public["cost"]))
    if payment.uses_cast_x:
        raise ValueError("Announced-X payment must resolve through the canonical scalar owner")
    return payment.to_dict()


def _live_announcement(host, *, ref: str, stack_id: str):
    """Reject colliding identities before interpreting any price, including zero."""
    if type(ref) is not str or not ref or type(stack_id) is not str or not stack_id:
        raise ValueError("Missing referenced stack identity")
    matches = [row for row in host.state.stack if row.ref == ref or row.stack_id == stack_id]
    if len(matches) != 1 or (matches[0].ref, matches[0].stack_id) != (ref, stack_id):
        raise ValueError("Stale or ambiguous referenced stack identity")
    return matches[0]


def live_spell_for_card(host, card, *, entry=False):
    """A spell and its card must uniquely identify each other on the stack."""
    cards = getattr(host.state, "cards", None)
    if card.zone != "stack" or (cards is None and not entry) or (cards is not None and cards.get(card.object_id) is not card):
        raise ValueError("Expected a current stack card")
    spells = [row for row in host.state.stack
              if row.kind in {"spell", "spell_copy"} and row.card_object_id == card.object_id]
    if len(spells) != 1:
        raise ValueError("Expected one live spell per stack card")
    spell, = spells
    # Entry projections may expose only the card link and cost facts.
    if entry and cards is None and not hasattr(spell, "ref") and not hasattr(spell, "stack_id"):
        return spell
    return _live_announcement(host, ref=spell.ref, stack_id=spell.stack_id)


def _announcement_x(row) -> int:
    from .casting_additional_costs import valid_announced_x

    if row.kind not in {"spell", "spell_copy", "activated_ability"} or not valid_announced_x(row.x_value):
        raise ValueError("Referenced cost lacks a valid announced X")
    return row.x_value


def referenced_cost_x(host, *, ref: str, stack_id: str) -> int:
    """CR 107.3e. Read only the named live announcement, including copies."""
    return _announcement_x(_live_announcement(host, ref=ref, stack_id=stack_id))


@dataclass(frozen=True, slots=True)
class _ReferencedManaCost:
    printed: str
    x: int

    @classmethod
    def effective(cls, printed, announced):
        """Keep the caller's layer-specific face, validating X before valuation."""
        from .casting_additional_costs import valid_announced_x

        if printed is None:
            printed = ""
        if type(printed) is not str:
            raise ValueError("Malformed referenced mana cost")
        if announced is None and "{X}" not in printed.upper():
            announced = 0
        if not valid_announced_x(announced):
            raise ValueError("Invalid X for effective mana cost")
        return cls(printed, announced if "{X}" in printed.upper() else 0)

    @classmethod
    def read(cls, host, card, *, spell=None):
        if host.state.cards.get(card.object_id) is not card:
            raise ValueError("Stale mana cost object")
        if card.zone == "stack":
            if spell is None or live_spell_for_card(host, card) is not spell:
                raise ValueError("Missing live spell for stack mana cost")
        elif spell is not None:
            raise ValueError("Referenced spell left the stack")
        printed = host._effective_card_data(card).get("mana_cost")
        # CR 107.3g/h. A spell's unrelated additional X never changes
        # a fixed mana cost. Elsewhere even a text-defined X is zero.
        if spell is None:
            return cls.effective(printed, 0)
        if type(printed) is str and "{X}" in printed.upper():
            return cls(printed, referenced_cost_x(host, ref=spell.ref, stack_id=spell.stack_id))
        return cls.effective(printed, spell.x_value)

    def mana_value(self) -> float:
        from ..selection.exile_cast import mana_value_of_cost

        return mana_value_of_cost(self.printed, x_value=self.x)

    def ordinary_payment(self) -> dict[str, int]:
        from ..util import ORDINARY_VARIABLE_MANA_PATTERN, mana_cost_to_vector

        if not re.fullmatch(ORDINARY_VARIABLE_MANA_PATTERN, self.printed):
            raise ValueError("Expected an ordinary payable mana cost")
        vector, symbols = mana_cost_to_vector(self.printed)
        if any(symbol != "X" for symbol in symbols):
            raise ValueError("Unsupported payment symbol")
        vector["GENERIC"] += len(symbols) * self.x
        return StackControllerPaymentCost(vector).to_dict()


def stack_mana_value(printed, announced) -> float:
    return _ReferencedManaCost.effective(printed, announced).mana_value()


def _target_spell_mana_value(host, target) -> int:
    card = host.state.cards.get(target.card_object_id or "")
    if card is None or card.zone != "stack":
        raise ValueError("Target spell lacks its current public face")
    amount = _ReferencedManaCost.read(host, card, spell=target).mana_value()
    if not amount.is_integer():
        raise ValueError("The target spell requires an integer mana value")
    return int(amount)


def bind_stack_controller_quantity_payment(host, effect, *, resolve):
    """Bind the live amount once before the payer can activate mana abilities."""
    if not _is_payment_effect(effect) or set(effect) != _PAYMENT_FIELDS:
        raise ValueError("Controller quantity payment fields are malformed")
    stack = effect["stack"]
    if stack == "$target.0":
        payer_reference = "$target.current_controller.0"
    elif type(stack) is str and _TARGET_GROUP_ROLE.fullmatch(stack):
        payer_reference = stack[:-2] + ".current_controller.0"
    else:
        raise ValueError("Controller quantity payment requires a declared spell target")
    if effect["player"] != payer_reference or effect["schema_version"] != STACK_CONTROLLER_QUANTITY_PAYMENT_VERSION:
        raise ValueError("Controller quantity payment lost its target-controller binding")
    cost = StackControllerPaymentCost(effect["cost"], effect["schema_version"])
    target_ref = resolve(stack)
    if target_ref is None:
        return {**effect, "stack": None}
    payer = resolve(payer_reference)
    target = next((row for row in host.state.stack if row.ref == target_ref), None)
    if target is not None:
        target = _live_announcement(host, ref=target_ref, stack_id=target.stack_id)
    if type(payer) is not str or not payer or target is None or target.kind not in {"spell", "spell_copy"} or target.controller != payer:
        raise ValueError("Controller quantity payment requires its current legal spell and payer")
    amount = cost.requirements["GENERIC"]
    if amount == TARGET_SPELL_TAX_MANA_VALUE:
        generic = _target_spell_mana_value(host, target)
    elif amount == COUNTER_PAYMENT_ONE_PLUS_PARTY:
        from ..self_cast_reductions import PartyRoles

        controller = resolve("$controller")
        if type(controller) is not str or not controller:
            raise ValueError("Party counter payment requires the spell controller")
        generic = 1 + PartyRoles.for_player(host, controller).size
    else:
        generic = resolve(amount)
    if type(generic) is not int or generic < 0:
        raise ValueError("Controller payment requires a known nonnegative integer")
    return {**effect, "schema_version": 2, "stack": target_ref, "player": payer,
            "cost": {**cost.to_dict(), "GENERIC": generic}}
