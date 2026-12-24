"""Compile the printed one-, two-, and three-pawprint mode block."""

from dataclasses import dataclass

from ..pawprint_modes import (
    PAWPRINT_FIELD, PAWPRINT_MECHANIC, PawprintModeBudget,
    REPEATABLE_MODE_FIELD, REPEATABLE_MODE_MECHANIC, FixedRepeatableModeChoices,
)
from . import regex_working_set as re
from .fixed_numbers import fixed_number
from .modal_templates import FixedNonrepeatingModalTemplate, fixed_nonrepeating_modal_template


@dataclass(frozen=True, slots=True)
class FixedRepeatableModalTemplate:
    body: FixedNonrepeatingModalTemplate
    budget: PawprintModeBudget | FixedRepeatableModeChoices

    @property
    def cost_schema(self):
        field = REPEATABLE_MODE_FIELD if isinstance(self.budget, FixedRepeatableModeChoices) else PAWPRINT_FIELD
        return {field: self.budget.to_dict()}

    def compiled(self):
        template, effects, schema, mechanics = self.body.compiled()
        if isinstance(self.budget, FixedRepeatableModeChoices):
            return f"fixed-repeatable-mode-{template}", effects, schema, (*mechanics, REPEATABLE_MODE_MECHANIC)
        return f"fixed-pawprint-{template}", effects, schema, (*mechanics, PAWPRINT_MECHANIC)


def fixed_pawprint_mode_template(material_rows, *, compile_effect):
    if len(material_rows) != 4:
        return None
    first = material_rows[0]
    header = re.fullmatch(
        r"choose up to (one|two|three|four|five|[1-5]) [{]p[}] worth of modes[.] "
        r"you may choose the same mode more than once[.]",
        first[1].casefold(),
    )
    if header is None:
        return None
    rows = [(first[0], "Choose one or more —", first[2])]
    for count, (raw, material, span) in enumerate(material_rows[1:], 1):
        prefix, separator, body = material.partition(" — ")
        if not separator or prefix != "{P}" * count or not body:
            return None
        rows.append((raw, "• " + body, span))
    body = fixed_nonrepeating_modal_template(rows, compile_effect=compile_effect)
    if body is None or body.context_prefix:
        return None
    limit = fixed_number(header[1])
    budget = PawprintModeBudget(schema_version=1 if limit == 5 else 2, printed_limit=limit)
    return FixedRepeatableModalTemplate(body, budget)


def fixed_repeatable_mode_template(material_rows, *, compile_effect):
    if not material_rows:
        return None
    from ..native_rules import native

    raw, header, span = material_rows[0]
    budget = native.OutcomeTemplates.fixed_repeatable_modal_budget(header, len(material_rows) - 1)
    if budget is None:
        return None
    version, ids = budget
    rows = ((raw, "Choose one or more —", span), *material_rows[1:])
    from ..rules.modal_zone_choices import modal_zone_choice

    def lower(text):
        return modal_zone_choice(text) or compile_effect(text)

    body = fixed_nonrepeating_modal_template(rows, compile_effect=lower)
    if body is None or body.context_prefix:
        return None
    count, _ = native.OutcomeTemplates.fixed_repeatable_shape(version)
    return FixedRepeatableModalTemplate(body, FixedRepeatableModeChoices(ids, count, version))
