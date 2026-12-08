"""Native target-payment receipt for a counter and post-counter Wizard condition."""

from _quorune_rules_native import CounterPaidWizard
from ..semantic_choices.model import SemanticChoiceError

CAPABILITY = "stack.counter.wizard_paid_mana_next_main"
MECHANIC = "counter-wizard-paid-mana-next-main"
INITIAL_VERSION = 8


def is_paid_wizard_counter(value):
    return CounterPaidWizard.marks(value)


def paid_wizard_counter_template(text):
    return CounterPaidWizard.compile(text)


def paid_wizard_counter_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return CounterPaidWizard.node(effects, target_schema, mechanic_ids)


def paid_wizard_counter_runtime_dependencies(program):
    return CounterPaidWizard.runtime(program)


def is_closed_paid_wizard_counter_program(program):
    try:
        required = paid_wizard_counter_runtime_dependencies(program)
    except (ValueError, TypeError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def bind_paid_wizard_counter(host, item, raw, resolve):
    target = resolve(raw["stack"]) if raw.get("schema_version") == INITIAL_VERSION else None
    return CounterPaidWizard.bind(host, item, raw, target)


def prepare_paid_wizard_counter(effect, context):
    try:
        return CounterPaidWizard.prepare(effect, context)
    except (ValueError, TypeError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
