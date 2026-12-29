from __future__ import annotations

"""Closed compiler owner for one fixed-mana optional effect payment."""

from copy import deepcopy
from dataclasses import dataclass
import hashlib
from . import regex_working_set as re
from typing import Any, Callable, Mapping

from ..util import mana_cost_to_vector, stable_json
from .effect_template_result import CompiledEffectTemplate, EffectTemplate


FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC = "fixed-optional-mana-payment"
FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY = (
    "effect.choice.optional_fixed_mana_payment"
)
OPTIONAL_MANA_PAYMENT_OPERATION = "offer_optional_mana_payment"

EffectCompiler = Callable[..., CompiledEffectTemplate]

_FIXED_ORDINARY_PAYMENT = re.compile(
    r"you may pay (?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+)\. "
    r"if you do, (?P<body>.+)",
    re.IGNORECASE,
)
_OPTIONAL_OPERATIONS = frozenset(
    {"offer_optional_effect", OPTIONAL_MANA_PAYMENT_OPERATION}
)


@dataclass(frozen=True, slots=True)
class FixedOptionalManaPaymentTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """One positive ordinary mana payment around one exact atomic effect."""

    component_template_id: str
    _requirements: Mapping[str, int]
    _component_effects: tuple[Mapping[str, Any], ...]
    _target_schema: Mapping[str, Any] | None
    mechanic_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        expected_keys = {"GENERIC", "W", "U", "B", "R", "G", "C"}
        if (
            not self.component_template_id
            or set(self._requirements) != expected_keys
            or any(
                type(amount) is not int or amount < 0
                for amount in self._requirements.values()
            )
            or not any(self._requirements.values())
            or len(self._component_effects) != 1
            or not self.mechanic_ids
            or self.mechanic_ids[0]
            != FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC
            or any(
                effect.get("op") in _OPTIONAL_OPERATIONS
                for effect in self._component_effects
            )
        ):
            raise ValueError("Fixed optional mana payment template is malformed")
        object.__setattr__(
            self,
            "_requirements",
            deepcopy(dict(self._requirements)),
        )
        object.__setattr__(
            self,
            "_component_effects",
            deepcopy(tuple(self._component_effects)),
        )
        object.__setattr__(self, "_target_schema", deepcopy(self._target_schema))

    @property
    def template_id(self) -> str:
        digest = hashlib.sha256(
            stable_json(
                {
                    "component": self.component_template_id,
                    "cost": self._requirements,
                    "effects": self._component_effects,
                    "target_schema": self._target_schema,
                }
            ).encode("utf-8")
        ).hexdigest()[:16]
        return f"fixed-optional-mana-payment-{digest}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": OPTIONAL_MANA_PAYMENT_OPERATION,
                "player": "$controller",
                "cost": deepcopy(dict(self._requirements)),
                "effects": deepcopy(list(self._component_effects)),
            },
        )

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        return deepcopy(self._target_schema)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return self.mechanic_ids


def fixed_optional_mana_payment_template(
    text: str,
    *,
    compile_effect: EffectCompiler,
) -> FixedOptionalManaPaymentTemplate | None:
    """Compile only a positive fixed ordinary cost and one exact body."""

    match = _FIXED_ORDINARY_PAYMENT.fullmatch(text.strip())
    if match is None:
        return None
    requirements, complex_symbols = mana_cost_to_vector(match.group("cost"))
    if complex_symbols or not any(requirements.values()):
        return None
    body = match.group("body").strip()
    if body.casefold().startswith(("you may ", "when you do,")):
        return None
    template_id, effects, target_schema, mechanics = compile_effect(body)
    if (
        template_id is None
        or len(effects) != 1
        or not mechanics
        or FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC in mechanics
        or any(effect.get("op") in _OPTIONAL_OPERATIONS for effect in effects)
    ):
        return None
    return FixedOptionalManaPaymentTemplate(
        component_template_id=template_id,
        _requirements=requirements,
        _component_effects=effects,
        _target_schema=target_schema,
        mechanic_ids=tuple(
            dict.fromkeys((FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC, *mechanics))
        ),
    )


def reviewed_fixed_optional_mana_payment_trigger_template(
    text: str,
    *,
    compile_trigger_effect: EffectCompiler,
    compile_effect: EffectCompiler,
    **context: Any,
) -> CompiledEffectTemplate:
    """Add this wrapper only at the whole triggered-effect boundary."""

    compiled = compile_trigger_effect(text, **context)
    if compiled[0] is not None:
        return compiled
    optional_payment = fixed_optional_mana_payment_template(
        text,
        compile_effect=lambda body: compile_effect(body, **context),
    )
    return optional_payment.compiled() if optional_payment is not None else compiled


def binding_aware_mandatory_source_counter_followup(binding, text: str, *, compile_result):
    from ..fixed_effect_payment import (
        FIXED_EFFECT_PAYMENT_MECHANIC, MANDATORY_SOURCE_COUNTER_FOLLOWUP_MECHANIC,
        MANDATORY_SOURCE_COUNTER_FOLLOWUP_VERSION, FixedEffectPaymentSpec,
    )
    from .damage_templates import source_pronoun_damage_effect_template

    match = re.fullmatch(
        r"Remove a \+1/\+1 counter from (?P<source>it|this creature)\. If you do, (?P<body>.+)",
        text, re.IGNORECASE,
    )
    if match is None or binding.active_zone != "battlefield":
        return None
    if (binding.event.value, binding.variant) == ("creature.attacks", "source_attacks_or_blocks"):
        damage = source_pronoun_damage_effect_template(match["body"])
        if damage is None:
            return None
        compiled, current = damage.compiled(), False
        operation = "damage"
    elif (binding.event.value == "spell.cast" and binding.event_condition is None
          and match["source"].casefold() == "this creature"):
        compiled, current = compile_result(match["body"])
        operation = "create_token"
    else:
        return None
    template, effects, target_schema, mechanics = compiled
    if template is None or len(effects) != 1 or effects[0].get("op") != operation:
        return None
    payment = FixedEffectPaymentSpec(
        "remove_source_counter", schema_version=4, counter_name="+1/+1", source_ref="$source.zone_object",
    )
    wrapper = {
        "op": OPTIONAL_MANA_PAYMENT_OPERATION, "schema_version": MANDATORY_SOURCE_COUNTER_FOLLOWUP_VERSION,
        "player": "$controller", "payment": payment.to_dict(), "effects": list(effects),
    }
    return ("fixed-mandatory-source-counter-followup-v1", (wrapper,), target_schema,
            (*mechanics, FIXED_EFFECT_PAYMENT_MECHANIC, MANDATORY_SOURCE_COUNTER_FOLLOWUP_MECHANIC)), current


def controller_upkeep_sacrifice_counter_impulse(binding, text, *, compile_result):
    """The whole if-paid instruction has two ordered, independently bound results."""
    from .trigger_result_binding_helpers import _is_upkeep

    if not _is_upkeep(binding, text) or " ".join(text.casefold().split()) != (
        "you may sacrifice another creature. if you do, put a +1/+1 counter on this creature "
        "and exile the top card of your library. you may play that card this turn."
    ):
        return None
    from ..rules.fixed_effect_payment_shapes import (
        UPKEEP_COUNTER_IMPULSE, fixed_effect_payment_node_capabilities,
        fixed_payment_result_capabilities, upkeep_counter_impulse_condition,
    )
    from .fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
    from .fixed_effect_payment_templates import fixed_effect_payment_spec
    from .impulse_access_templates import fixed_impulse_access_effect_template
    from .source_self_effect_templates import pin_source_result_incarnation

    if binding.event_condition != upkeep_counter_impulse_condition():
        return None
    price = fixed_effect_payment_spec("sacrifice another creature")
    counter, _ = compile_result("Put a +1/+1 counter on this creature.")
    impulse = fixed_impulse_access_effect_template(
        "Exile the top card of your library. You may play that card this turn."
    )
    if (price is None or price.schema_version != 6 or counter[0] is None or counter[2] is not None
            or len(counter[1]) != 1 or impulse is None):
        return None
    counter = pin_source_result_incarnation(counter)
    _, access, schema, access_mechanics = impulse.compiled()
    if schema is not None or len(access) != 1:
        return None
    results = (*counter[1], *access)
    mechanics = (FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, *counter[3], *access_mechanics)
    if not fixed_payment_result_capabilities(effects=results, target_schema=None, mechanic_ids=mechanics):
        return None
    wrapper = {
        "op": OPTIONAL_MANA_PAYMENT_OPERATION, "schema_version": 2, "player": "$controller",
        "payment": price.to_dict(), "effects": list(results),
    }
    mechanics = (FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC, *mechanics)
    required = fixed_effect_payment_node_capabilities(effects=(wrapper,), target_schema=None, mechanic_ids=mechanics)
    if UPKEEP_COUNTER_IMPULSE not in required:
        return None
    return ("upkeep-other-creature-counter-impulse-v1", (wrapper,), None, mechanics), True


def binding_aware_optional_mana_payment_template(
    text: str,
    *,
    compile_result: Callable[[str], tuple[CompiledEffectTemplate, bool]],
    source_is_permanent: bool | None = None,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Keep the trigger's reference binding inside the existing payment owner."""
    requires_current_ability = False

    def compile_body(body: str) -> CompiledEffectTemplate:
        nonlocal requires_current_ability
        compiled, requires_current = compile_result(body)
        requires_current_ability = requires_current
        return compiled

    payment = fixed_optional_mana_payment_template(text, compile_effect=compile_body)
    if payment is None:
        from .fixed_effect_payment_templates import bound_cast_copy_payment, fixed_effect_payment_template
        if source_is_permanent is True:
            copy = bound_cast_copy_payment(text, compile_effect=compile_body)
            if copy is not None:
                return copy, requires_current_ability
        compiled = fixed_effect_payment_template(
            text, compile_effect=compile_body, source_is_permanent=source_is_permanent,
        )
        if compiled is not None:return compiled, requires_current_ability
    if payment is None:
        return None
    return payment.compiled(), requires_current_ability


__all__ = [
    "FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY",
    "FIXED_OPTIONAL_MANA_PAYMENT_MECHANIC",
    "OPTIONAL_MANA_PAYMENT_OPERATION",
    "FixedOptionalManaPaymentTemplate",
    "fixed_optional_mana_payment_template",
    "binding_aware_optional_mana_payment_template",
    "reviewed_fixed_optional_mana_payment_trigger_template",
]
