from __future__ import annotations

"""Closed fixed color choices for mana produced during resolution."""

from dataclasses import dataclass
from typing import Any, Mapping
from .mana_restriction_model import canonical_mana_spend_restriction

RESOLUTION_MANA_CHOICE_CAPABILITY='mana.production.fixed_resolution_choice'
MANA_COLORS=tuple('WUBRG')
RESTRICTED_RESOLUTION_MANA_VERSION = 5
SPELL_RESTRICTED_CHOICE_VERSION = 6
DRAGON_SPELL_MANA = canonical_mana_spend_restriction((("spell", "subtypes_any", ("dragon",)),))
RESTRICTED_OUTPUT_CAPABILITY = "mana.activated.restricted_fixed_output"
RETAINED_CHOICE_CAPABILITY = "mana.production.turn_retained_color"
RETAINED_CHOICE_VERSION = 7


def retained_amount(mode, committed=None):
    from .native_rules import native

    if type(mode) is not str or (committed is not None and type(committed) is not int):
        raise ValueError("Malformed retained mana quantity")
    try:
        return native.turn_retained_color(mode, committed)
    except (OverflowError, AttributeError) as exc:
        raise ValueError("Retained mana quantity unavailable") from exc


@dataclass(frozen=True, slots=True)
class RetainedColorChoice:
    mode: str
    amount: int | str
    colors = MANA_COLORS

    @property
    def selection(self):
        return "combination" if self.mode == "attacking_power" else "one_color"

    @property
    def spend_restriction(self):
        if self.mode == "attacking_power":
            return canonical_mana_spend_restriction((("spell", "any", ()),))
        return None

    @classmethod
    def printed(cls, mode):
        if mode == "attacking_power":
            return cls(mode, "current_attacking_power")
        return cls(mode, "$context.amount" if mode == "combat_damage" else retained_amount(mode))

    def effect(self):
        return {"op": "choose_mana", "schema_version": RETAINED_CHOICE_VERSION,
                "player": "$controller", "source": "$source", "selection": self.selection,
                "amount": self.amount, "retain_until": "end_of_turn", "production": self.mode}

    @classmethod
    def decode(cls, value, *, resolved=False, continuation=False):
        spec = cls.printed(value.get("production"))
        if resolved and spec.mode in ("combat_damage", "attacking_power"):
            spec = cls(spec.mode, retained_amount(spec.mode, value.get("amount")))
        expected = spec.effect()
        if resolved:
            for key in ("player", "source"):
                if type(value.get(key)) is not str or not value[key]:
                    raise ValueError("Unbound retained color choice")
                expected[key] = value[key]
        if continuation:
            if type(value.get("_retained_stack")) is not str or not value["_retained_stack"]:
                raise ValueError("Missing retained mana stack reference")
            expected.update(_choice_actor=value["player"], _source_ref=value["source"],
                            _retained_stack=value["_retained_stack"])
        if (dict(value) != expected or type(value.get("amount")) is not type(spec.amount)
                or type(value.get("schema_version")) is not int):
            raise ValueError("Retained mana requires the exact one-color output")
        return spec


@dataclass(frozen=True,slots=True)
class ResolutionManaChoiceSpec:
    selection: str
    amount: int
    colors: tuple[str, ...] = MANA_COLORS
    spend_restriction: str | None = None

    def __post_init__(self):
        if self.spend_restriction is not None and (
            self.spend_restriction != DRAGON_SPELL_MANA or self.selection != "combination"
            or self.amount not in (2, 4) or self.colors != MANA_COLORS
        ):
            raise ValueError("Spell-restricted resolution mana requires its complete printed color allocation")
        if type(self.selection) is not str or self.selection not in {'one_color','combination'} or type(self.amount) is not int or not 1<=self.amount<=10:
            raise ValueError('Resolution mana choice requires a closed color selection and positive fixed amount')
        if self.colors != MANA_COLORS and (self.selection != "one_color" or self.amount != 1
                or not isinstance(self.colors, tuple) or len(self.colors) != 2
                or any(type(color) is not str or color not in MANA_COLORS for color in self.colors)
                or self.colors != tuple(sorted(set(self.colors)))):
            raise ValueError("Restricted resolution mana requires a canonical pair and one mana")

    def effect(self):
        result = {'op':'choose_mana','schema_version':2,'player':'$controller','source':'$source',
                  'selection':self.selection,'amount':self.amount}
        if self.colors != MANA_COLORS:
            result.update(schema_version=RESTRICTED_RESOLUTION_MANA_VERSION, colors=list(self.colors))
        if self.spend_restriction is not None:
            result.update(schema_version=SPELL_RESTRICTED_CHOICE_VERSION, spend_restriction=self.spend_restriction)
        return result

    @classmethod
    def from_effect(cls,value:Mapping[str,Any],*,continuation:bool=False):
        if not isinstance(value, Mapping):
            raise ValueError('Fixed resolution mana choice fields are malformed')
        version = value.get("schema_version")
        if version == RETAINED_CHOICE_VERSION:
            return RetainedColorChoice.decode(value, continuation=continuation, resolved=continuation)
        fields={'op','schema_version','player','source','selection','amount'}
        if continuation:fields|={'_choice_actor','_source_ref'}
        if version == RESTRICTED_RESOLUTION_MANA_VERSION:
            fields.add("colors")
        if version == SPELL_RESTRICTED_CHOICE_VERSION:
            fields.add("spend_restriction")
            if value.get("spend_restriction") != DRAGON_SPELL_MANA:
                raise ValueError("The original spell spending restriction is required")
        if (set(value)!=fields or value['op']!='choose_mana' or type(version) is not int
                or version not in (2, RESTRICTED_RESOLUTION_MANA_VERSION, SPELL_RESTRICTED_CHOICE_VERSION)
                or any(type(value[k]) is not str or not value[k] for k in ('player','source'))):
            raise ValueError('Fixed resolution mana choice fields are malformed')
        colors = value.get("colors", MANA_COLORS)
        if not isinstance(colors, (list, tuple)) or version == RESTRICTED_RESOLUTION_MANA_VERSION and len(colors) != 2:
            raise ValueError("Restricted resolution mana requires its two declared colors")
        return cls(value['selection'],value['amount'],tuple(colors),value.get('spend_restriction'))


def resolution_mana_choice_dependencies(value:Any)->tuple[str,...]:
    if not isinstance(value,Mapping) or value.get('op')!='choose_mana' or not ({'schema_version','selection','source'}&set(value)):
        return ()
    from .variable_resolution_mana_model import (
        OPTIONAL_TARGET_MANA_CHOICE_VERSION, VariableResolutionManaChoiceSpec, VARIABLE_RESOLUTION_MANA_CAPABILITY,
    )
    if value.get('schema_version') in {3, OPTIONAL_TARGET_MANA_CHOICE_VERSION}:
        VariableResolutionManaChoiceSpec.from_effect(value)
        return (RESOLUTION_MANA_CHOICE_CAPABILITY,VARIABLE_RESOLUTION_MANA_CAPABILITY)
    fixed = ResolutionManaChoiceSpec.from_effect(value)
    if isinstance(fixed, RetainedColorChoice):
        if fixed.mode == "attacking_power":
            return (RESOLUTION_MANA_CHOICE_CAPABILITY, RETAINED_CHOICE_CAPABILITY, RESTRICTED_OUTPUT_CAPABILITY,
                    "mana.production.retained_attacking_power")
        return (RESOLUTION_MANA_CHOICE_CAPABILITY, RETAINED_CHOICE_CAPABILITY)
    if fixed.spend_restriction:
        return (RESOLUTION_MANA_CHOICE_CAPABILITY, RESTRICTED_OUTPUT_CAPABILITY)
    return (RESOLUTION_MANA_CHOICE_CAPABILITY,)
