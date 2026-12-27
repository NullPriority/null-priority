from __future__ import annotations

"""Fixed target changes for a single selected spell or ability."""

from collections.abc import Mapping
from dataclasses import dataclass

from .replacement.immutable import thaw_value


SINGLE_ANNOUNCED_STACK_TARGET = "single_announced_stack_target"
ANNOUNCED_STACK_TARGET = "announced_stack_target"
POWER_ADJUSTED_RETARGET_ROLL = "power_adjusted_retarget_roll"
COPY_AFTER_RETARGET = "_copy_after_power_adjusted_retarget"
MANDATORY_STACK_TARGET_CHANGE_FIELD = "mandatory_single_stack_target_change"
OPTIONAL_STACK_TARGET_CHANGE_FIELD = "optional_stack_target_change"
STACK_SPELL_CONTROL_FIELD = "stack_spell_control"
STACK_SPELL_CONTROL_CONTEXT = "stack_spell_control_history"
STACK_TARGET_CHANGE_PAYMENT_VERSION = 15
STACK_TARGET_SPELL_MANA_VALUE_LOSS_KIND = "stack_target_spell_mana_value_loss"
GREATEST_REVEAL_FIELD = "greatest_reveal_change"
STACK_TARGET_CHANGE_FIELDS = frozenset((
    MANDATORY_STACK_TARGET_CHANGE_FIELD, OPTIONAL_STACK_TARGET_CHANGE_FIELD, GREATEST_REVEAL_FIELD,
))
REPRESENTED_STACK_TARGET_CHANGE_KINDS = frozenset(("spell", "spell_copy", "activated_ability", "triggered_ability"))


@dataclass(frozen=True, slots=True)
class SingleStackTargetChangeSpec:
    spell_or_ability: bool

    def __post_init__(self):
        if type(self.spell_or_ability) is not bool:
            raise ValueError("Single stack target change requires an exact stack scope")

    @property
    def effects(self):
        return ({"op": "retarget_stack_item", "stack": "$target.0", MANDATORY_STACK_TARGET_CHANGE_FIELD: 1},)

    @property
    def target_schema(self):
        return {
            "zones": ["stack"],
            "categories": ["spell", "ability"] if self.spell_or_ability else ["spell"],
            "predicate": SINGLE_ANNOUNCED_STACK_TARGET,
            "count": 1,
        }


def stack_target_spell_mana_value_loss_amount():
    return {
        "kind": STACK_TARGET_SPELL_MANA_VALUE_LOSS_KIND,
        "schema_version": 1,
        "stack": "$target.0",
    }


def stack_target_change_with_mana_value_loss_effects():
    return (
        *SingleStackTargetChangeSpec(False).effects,
        {"op": "lose_life", "player": "$controller", "amount": stack_target_spell_mana_value_loss_amount()},
    )


@dataclass(frozen=True, slots=True)
class OptionalStackTargetChangeSpec:
    spell_or_ability: bool

    def __post_init__(self):
        if type(self.spell_or_ability) is not bool:
            raise ValueError("Optional stack target change requires an exact stack scope")

    @property
    def effects(self):
        return ({"op": "retarget_stack_item", "stack": "$target.0", OPTIONAL_STACK_TARGET_CHANGE_FIELD: 1},)

    @property
    def target_schema(self):
        return {
            "zones": ["stack"],
            "categories": ["spell", "ability"] if self.spell_or_ability else ["spell"],
            "source_exclusion": True,
            "count": 1,
        }


def optional_instant_sorcery_retarget_and_copy():
    from .stack_spell_copy_model import FixedStackSpellCopySpec

    copy = FixedStackSpellCopySpec()
    return (*OptionalStackTargetChangeSpec(False).effects, *copy.effects), copy.target_schema, copy.mechanics


def power_adjusted_retarget_roll():
    return {"op": "retarget_stack_item", "stack": "$target.0", POWER_ADJUSTED_RETARGET_ROLL: 1}


def power_adjusted_retarget_target_schema():
    return {**OptionalStackTargetChangeSpec(True).target_schema, "predicate": ANNOUNCED_STACK_TARGET}


def matches_announced_stack_target(item):
    from .selection.target_query import TargetSlotQuery

    return (
        item.kind in REPRESENTED_STACK_TARGET_CHANGE_KINDS
        and TargetSlotQuery.for_item(item).count > 0
    )


@dataclass(frozen=True, slots=True)
class StackSpellControlSpec:
    noncreature_only: bool

    def __post_init__(self):
        if type(self.noncreature_only) is not bool:
            raise ValueError("Spell control requires one exact spell scope")

    @property
    def effects(self):
        acquire = {
            "op": "gain_control", "stack": "$target.0",
            "controller": "$controller", STACK_SPELL_CONTROL_FIELD: 1,
        }
        return acquire, *OptionalStackTargetChangeSpec(False).effects

    @property
    def target_schema(self):
        schema = OptionalStackTargetChangeSpec(False).target_schema
        if self.noncreature_only:
            schema["types_none"] = ["creature"]
        return schema


def validate_stack_spell_control_effect(effect, *, resolved=False):
    fields = {"op", "stack", "controller", STACK_SPELL_CONTROL_FIELD}
    if resolved and "reason" in effect:
        fields.add("reason")
    marker = effect.get(STACK_SPELL_CONTROL_FIELD)
    if (set(effect) != fields or effect.get("op") != "gain_control"
            or type(marker) is not int or marker != 1):
        raise ValueError("Spell control requires the closed stack effect")
    stack = effect["stack"]
    controller = effect["controller"]
    if resolved:
        if any(type(value) is not str or not value for value in (stack, controller)):
            raise ValueError("Spell control requires its resolved stack and controller")
    elif (stack, controller) != ("$target.0", "$controller"):
        raise ValueError("Spell control requires the selected spell and resolving controller")


@dataclass(frozen=True, slots=True)
class StackSpellControlHistory:
    default_controller: str
    acquired_controllers: tuple[str, ...] = ()

    def __post_init__(self):
        if (
            type(self.default_controller) is not str or not self.default_controller
            or type(self.acquired_controllers) is not tuple
            or any(type(seat) is not str or not seat for seat in self.acquired_controllers)
            or len(set(self.acquired_controllers)) != len(self.acquired_controllers)
        ):
            raise ValueError("Malformed stack spell control history")

    @property
    def controller(self):
        return self.acquired_controllers[-1] if self.acquired_controllers else self.default_controller

    def acquire(self, actor):
        earlier = tuple(seat for seat in self.acquired_controllers if seat != actor)
        return type(self)(self.default_controller, (*earlier, actor))

    def without(self, departing):
        return type(self)(self.default_controller, tuple(seat for seat in self.acquired_controllers if seat not in departing))

    def to_dict(self):
        return {"schema_version": 1, "default_controller": self.default_controller,
                "acquired_controllers": list(self.acquired_controllers)}

    @classmethod
    def from_dict(cls, value):
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "default_controller", "acquired_controllers"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or not isinstance(value["acquired_controllers"], list)
        ):
            raise ValueError("Malformed versioned stack spell control history")
        return cls(value["default_controller"], tuple(value["acquired_controllers"]))


def stack_target_change_payment_effect():
    change, = SingleStackTargetChangeSpec(False).effects
    return {
        "op": "offer_optional_mana_payment", "schema_version": STACK_TARGET_CHANGE_PAYMENT_VERSION,
        "player": "$target.current_controller.0", "stack": "$target.0",
        "cost": {"GENERIC": 2, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
        "declined_effects": [change],
    }


def is_stack_target_change_payment(effect):
    return (
        effect.get("op") == "offer_optional_mana_payment"
        and type(effect.get("schema_version")) is int
        and effect["schema_version"] == STACK_TARGET_CHANGE_PAYMENT_VERSION
    )


def validate_stack_target_change_payment_effect(effect, *, resolved=False):
    expected = stack_target_change_payment_effect()
    value = thaw_value(effect)
    cost = value.get("cost")
    declined = value.get("declined_effects")
    if (
        not is_stack_target_change_payment(value)
        or not isinstance(cost, Mapping) or any(type(amount) is not int for amount in cost.values())
        or not isinstance(declined, list) or len(declined) != 1
        or not isinstance(declined[0], Mapping)
        or not is_mandatory_single_stack_target_change(declined[0])
    ):
        raise ValueError("Spell target change requires its exact fixed controller payment")
    if resolved:
        stack = value.get("stack")
        player = value.get("player")
        if any(type(field) is not str or not field for field in (stack, player)):
            raise ValueError("Spell target change payment requires its current spell and controller")
        expected.update(player=player, stack=stack)
        expected["declined_effects"][0]["stack"] = stack
    if value != expected:
        raise ValueError("Spell target change requires its original payer, fixed cost and declined instruction")


def matches_single_announced_stack_target(item):
    from .selection.target_query import TargetSlotQuery

    return (
        item.kind in REPRESENTED_STACK_TARGET_CHANGE_KINDS
        and TargetSlotQuery.for_item(item).count == 1
    )


def _has_exact_target_change_marker(effect, field):
    if field not in effect:
        return False
    marker = effect[field]
    if (
        effect.get("op") != "retarget_stack_item" or type(marker) is not int or marker != 1
        or len(STACK_TARGET_CHANGE_FIELDS.intersection(effect)) != 1
    ):
        raise ValueError("Stack target change version or selection policy is invalid")
    return True


def is_mandatory_single_stack_target_change(effect):
    return _has_exact_target_change_marker(effect, MANDATORY_STACK_TARGET_CHANGE_FIELD)


def is_optional_stack_target_change(effect):
    return _has_exact_target_change_marker(effect, OPTIONAL_STACK_TARGET_CHANGE_FIELD)


TARGET_CHOICE_EVENT = "player.chose_targets.v1"
GREATEST_REVEAL_CAPABILITY = "trigger.targets_chosen.clash_greatest_mv_change_targets"
GREATEST_REVEAL_OP = "greatest_reveal_target_change"


@dataclass(frozen=True, slots=True)
class GreatestRevealTargetChange:
    """The affected object is an event reference, never another target."""

    stack: str
    excluded_name: str

    def __post_init__(self):
        if any(type(value) is not str or not value.strip() for value in (self.stack, self.excluded_name)):
            raise ValueError("A reveal target change requires a stack reference and an excluded name")

    @property
    def effect(self):
        return {"op": GREATEST_REVEAL_OP, "stack": self.stack, "excluded_name": self.excluded_name,
                GREATEST_REVEAL_FIELD: 1}

    def committed(self, reveals):
        from .replacement.immutable import FrozenMap
        from .rules.committed_quantity_followups import CommittedQuantityFollowup

        # Compare only actual reveals. A zero-valued card can win alone.
        seen_seats, seen_cards = set(), set()
        maximum, winner = -1, None
        for seat, ref, value in reveals:
            if (type(seat) is not str or not seat or seat in seen_seats
                    or type(ref) is not str or not ref or ref in seen_cards
                    or type(value) is not int or value < 0):
                raise ValueError("Invalid simultaneous library reveal")
            seen_seats.add(seat)
            seen_cards.add(ref)
            if value > maximum:
                maximum, winner = value, seat
            elif value == maximum:
                winner = None
        if winner is None:
            return CommittedQuantityFollowup(())
        return CommittedQuantityFollowup((FrozenMap({
            **self.effect, "player": winner, "reveals": reveals,
        }),))
