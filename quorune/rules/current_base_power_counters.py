"""Host bindings for native current/base power counter resolution."""

from dataclasses import dataclass

from ..native_rules import native
CurrentBasePowerCounters = native.CurrentBasePowerCounters
from ..semantic_choices.model import SemanticChoiceError
from .rdup_5_common import is_closed_native_program


OPERATION = "place_controller_power_above_base_counters"
MECHANIC = "controller-power-above-base-counters"
CAPABILITY = "counter.producer.controller_power_above_base"
ALLOCATION_VERSION = 2


def current_base_power_template(binding, body):
    return CurrentBasePowerCounters.compile(binding, body)


def current_base_power_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return CurrentBasePowerCounters.node(effects, target_schema, mechanic_ids)


def current_base_power_runtime_dependencies(program):
    return CurrentBasePowerCounters.runtime(program)


def is_closed_current_base_power_program(program):
    return is_closed_native_program(current_base_power_runtime_dependencies, program)


def current_base_power_snapshot(host, actor, item):
    return CurrentBasePowerCounters.snapshot(host, actor, item)


def validate_current_base_power_shares(shares, *, refs, counter_name, amount, maximum_targets, version):
    return CurrentBasePowerCounters.shares(shares, refs, counter_name, amount, maximum_targets, version)


@dataclass(frozen=True, slots=True)
class CurrentBasePowerCounterHandler:
    operation: str = OPERATION
    handler_id: str = "choice.counter.controller-power-above-base.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2c", "CR 613.4", "CR 614.16")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("PlaceCountersOnTargetsIntent", "resolve_counter_placement_targets")
    replay_fixture: str = "controller-power-above-base-counters"
    test_modules: tuple[str, ...] = ("tests.test_batch_b_current_base_power",)

    def prepare(self, effect, context):
        try:
            return CurrentBasePowerCounters.prepare(effect, context)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("The counter result has no player choice")
