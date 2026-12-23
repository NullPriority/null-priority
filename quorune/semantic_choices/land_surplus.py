"""Controller-relative land deficit search after a permanent leaves play."""
from dataclasses import dataclass

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, requested_preparation

OP = "choose_land_surplus_opponent"
CAP = "library.search.land_surplus_allocation"
VERSION = 109
DEPS = (CAP, "library.search.ordered_destination_allocation", "library.search.fixed_counted",
        "library.shuffle.fixed_controller", "zone.entry.tapped_state",
        "trigger.event.normalized_zone_change", "trigger.placement.apnap")
EFFECT = {"op": OP, "player": "$controller"}


def dependencies(program):
    from ..rules.effect_shape_walkers import nested_effects
    if CAP not in program.capability_dependencies and not any(
        e.get("op") == OP or (e.get("op") == "search" and "land_surplus_opponent" in e)
        for e in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if ((program.event, program.active_zone) != ("permanent.leave.self", "battlefield")
            or program.event_condition or program.handlers or program.target_schema is not None
            or program.cost_schema is not None or tuple(program.effects) != (EFFECT,)):
        raise ValueError("Expected the complete non-target departure search")
    return DEPS


def differences(query, actor):
    counts = {seat: 0 for seat in query.active_seats}
    for row in query.objects(zones=("battlefield",)):
        if row.controller in counts and "land" in row.types:
            counts[row.controller] += 1
    if actor not in counts:
        raise SemanticChoiceError("Inactive search controller")
    return {seat: n - counts[actor] for seat, n in counts.items() if n > counts[actor]}


def search(opponent, count):
    return FrozenMap({"op": "search", "schema_version": VERSION, "zone": "library",
        "selector": {"types": ["land"], "subtypes_any": ["plains"]},
        "count": {"minimum": 0, "maximum": count}, "destination": "hand",
        "reveal": True, "shuffle_after": True, "shuffle_before_placement": False,
        "land_surplus_opponent": opponent})


def validate(effect):
    retained = {k: v for k, v in effect.items() if k not in {"_search_completion", "_replacement_selections"}}
    opponent = retained.get("land_surplus_opponent")
    bounds = retained.get("count")
    if not isinstance(bounds, (dict, FrozenMap)):
        raise GameRuleError("Missing land difference")
    limit = bounds.get("maximum")
    if (type(limit) is not int or limit < 0 or type(bounds.get("minimum")) is not int
            or type(effect.get("schema_version")) is not int
            or (opponent is None) != (limit == 0) or opponent is not None and type(opponent) is not str
            or retained.get("reveal") is not True or retained.get("shuffle_after") is not True
            or retained.get("shuffle_before_placement") is not False
            or FrozenMap(retained) != search(opponent, limit)):
        raise GameRuleError("Invalid ordered Plains search")


def require_resolution(host, item, effect):
    from ..selection.land_difference_search import land_surpluses
    validate(effect)
    program = host.semantics.get(item.semantic_key)
    choices = land_surpluses(host, item.controller)
    opponent = effect["land_surplus_opponent"]
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not dependencies(program) or item.context.get("currently_resolving") is not True
            or (opponent not in choices if choices else opponent is not None)
            or choices.get(opponent, 0) != effect["count"]["maximum"]):
        raise GameRuleError("Stale land difference or departure source")


@dataclass(frozen=True, slots=True)
class LandSurplusChoice:
    operation: str = OP
    handler_id: str = "choice.search.land-surplus.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.6c", "608.2d", "701.23a", "701.23b", "701.24a")
    capability_dependencies: tuple[str, ...] = (CAP,)
    continuation_fields: tuple[str, ...] = ("player", "_choice_actor", "_surpluses")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("SemanticChoiceCompletion.prepend_effects", "HiddenSearchOwnerMixin")
    replay_fixture: str = "departure-land-surplus"
    test_modules: tuple[str, ...] = ("tests.test_land_difference_search",)

    def prepare(self, effect, context):
        actor = context.actor
        if actor != context.stack_controller or dict(effect) != {"op": OP, "player": actor}:
            raise SemanticChoiceError("Invalid land difference choice")
        options = differences(context.query, actor)
        if not options:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="No eligible opponent",
                prepend_effects=(search(None, 0),),
            )
        return requested_preparation(
            prompt="Choose an opponent who controls more lands than you.",
            choice=ScalarChoice(field_name="choice", legal_values=tuple(options)),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": OP}),
            continuation_effect=FrozenMap({**effect, "_choice_actor": actor, "_surpluses": options}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get("_choice_actor")
        options = differences(query, actor)
        opponent = response.get("choice")
        if (effect != FrozenMap({"op": OP, "player": actor, "_choice_actor": actor, "_surpluses": options})
                or type(opponent) is not str or opponent not in options):
            raise SemanticChoiceError("Choose an offered opponent")
        return SemanticChoiceCompletion(prepend_effects=(search(opponent, options[opponent]),))
