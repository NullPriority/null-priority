"""Native last-known counter and private owned-land entry bindings."""

from dataclasses import dataclass

from _quorune_rules_native import CounteredDeathLand
from ..semantic_choices.model import SemanticChoiceError

OPERATION = "choose_countered_death_land"
MECHANIC = "countered-death-optional-land-entry"
CAPABILITY = "zone.battlefield.countered_death_optional_land_entry"


def countered_death_condition():
    return CounteredDeathLand.condition()


def countered_death_land_template(binding, body):
    return CounteredDeathLand.compile(binding, body)


def countered_death_land_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return CounteredDeathLand.node(effects, target_schema, mechanic_ids)


def countered_death_land_runtime_dependencies(program):
    return CounteredDeathLand.runtime(program)


def countered_death_land_snapshot(host, actor, item):
    return CounteredDeathLand.snapshot(host, actor, item)


def is_closed_countered_death_land_program(program):
    try:
        required = countered_death_land_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


@dataclass(frozen=True, slots=True)
class CounteredDeathLandHandler:
    operation: str = OPERATION
    handler_id: str = "choice.zone.countered-death-owned-land.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.6c", "CR 608.2c", "CR 614.1")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("candidates",)
    private_data: tuple[str, ...] = ("candidates",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent", "zone.change.destination_replacement")
    replay_fixture: str = "countered-death-owned-land"
    test_modules: tuple[str, ...] = ("tests.test_batch_b_countered_death_land",)

    def prepare(self, effect, context):
        try:
            return CounteredDeathLand.prepare(effect, context)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    def complete(self, continuation, response, query):
        try:
            return CounteredDeathLand.complete(continuation, response, query)
        except (ValueError, TypeError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
