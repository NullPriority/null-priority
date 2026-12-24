"""Compile one complete modal spell with a fixed tap or discard per extra mode."""

from dataclasses import dataclass

from ..escalate_tap_model import ESCALATE_DISCARD_MECHANIC, EscalateDiscardModeSpec, EscalateTapModeSpec
from .modal_templates import FixedNonrepeatingModalTemplate, fixed_nonrepeating_modal_template


@dataclass(frozen=True, slots=True)
class FixedEscalateSelectionTemplate:
    body: FixedNonrepeatingModalTemplate
    price: EscalateTapModeSpec | EscalateDiscardModeSpec

    @property
    def cost_schema(self):
        return {self.price.field: self.price.to_dict()}

    def compiled(self):
        template, effects, schema, mechanics = self.body.compiled()
        if isinstance(self.price, EscalateDiscardModeSpec):
            # A legacy broad trust list for the mode effects cannot authorize the payment.
            mechanics = (*mechanics, ESCALATE_DISCARD_MECHANIC)
        return f"fixed-escalate-{self.price.price_name}-{template}", effects, schema, mechanics


def fixed_escalate_tap_template(material_rows, *, compile_effect):
    if len(material_rows) != 5:
        return None
    price = " ".join(material_rows[0][1].replace("—", " ").casefold().split())
    if price == "escalate tap an untapped creature you control.":
        model = EscalateTapModeSpec
    elif material_rows[0][1].casefold() == "escalate—discard a card.":
        model = EscalateDiscardModeSpec
    else:
        return None
    body = fixed_nonrepeating_modal_template(material_rows[1:], compile_effect=compile_effect)
    if body is None or body.context_prefix:
        return None
    policy = model(tuple(body.target_schema["modes"]))
    try:
        policy.validate_schema(body.target_schema)
    except ValueError:
        return None
    return FixedEscalateSelectionTemplate(body, policy)
