"""Resolution-only sector selection. Membership is never continuation data."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import StateInvariantError
from ..replacement.immutable import FrozenMap, immutable_fingerprint
from ..rules.sectors import Sector, SectorInstruction, sector_choice, sector_members
from ..semantic_runtime.context import semantic_source_context
from .context import SnapshotSemanticChoiceQuery
from .model import SemanticChoiceError, intent_completion, requested_preparation


_PRICES = {
    SectorInstruction.BLOCK: 1,
    SectorInstruction.COUNTER: -1,
    SectorInstruction.DESTROY: -5,
}
SECTOR_CHOICES = (SectorInstruction.COUNTER.value, SectorInstruction.DESTROY.value)


def _sector_instruction(program):
    from ..rules.loyalty_spell_results import loyalty_result_cost_is_closed

    if len(program.effects) != 1:
        raise ValueError("A sector activation requires one instruction")
    effect, = program.effects
    op = SectorInstruction(effect["op"])
    if (type(effect["op"]) is not str or effect != op.effect()
            or program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.trigger_limit is not None
            or program.target_schema is not None or program.provenance.get("granted_only")
            or not loyalty_result_cost_is_closed(program.cost_schema, _PRICES[op])):
        raise ValueError("Sector instruction requires its exact untargeted loyalty ability")
    return op


def supports_sector_operation(program, operation):
    """Validate generated syntax before the compiler attaches its activation catalog."""
    from ..compiler.sector_abilities import SECTOR_CAPABILITIES

    try:
        op = _sector_instruction(program)
        if (operation != op.value or program.destination is not None
                or not set(SECTOR_CAPABILITIES) <= set(program.capability_dependencies)):
            return False
        if op is not SectorInstruction.BLOCK:
            from .defaults import default_semantic_choice_registry

            handler = default_semantic_choice_registry().handler_for_operation(operation)
            if not isinstance(handler, SectorSelectionHandler) or handler.instruction is not op:
                return False
        if program.handlers:
            return bool(sector_program_dependencies(program))
        # Both trusted and provisional generated groups acquire their catalog
        # after construction. This narrow intermediate form cannot bind or run.
        provenance = program.provenance
        span = provenance.get("source_span")
        return (
            "generated_oracle_ir" in program.coverage and "activated_ability" in program.coverage
            and provenance.get("template_id") == op.value.replace("_", "-") + "-v1"
            and provenance.get("face_id") == "front" and isinstance(span, Mapping)
            and type(span.get("line")) is int and span["line"] > 0
            and program.ability_id == f"ability:ab{span['line']}"
            and bool(program.oracle_id) and program.key == f"{program.oracle_id}:{program.ability_id}"
        )
    except (KeyError, TypeError, ValueError):
        return False


def sector_program_dependencies(program):
    """Binding, closure and execution always require the completed activation catalog."""
    from ..compiler.sector_abilities import SECTOR_CAPABILITIES
    from ..rules.linked_loyalty_exile_shapes import has_plain_loyalty_catalog

    if not any(isinstance(effect, Mapping) and isinstance(effect.get("op"), str)
               and effect["op"] in _PRICES for effect in program.effects):
        return ()
    _sector_instruction(program)
    if not has_plain_loyalty_catalog(program, require_semantic_key=True):
        raise ValueError("Sector activation lost its original loyalty catalog")
    return SECTOR_CAPABILITIES


def _resolving(host, item, actor, op):
    from ..stack_resolution import require_live_resolution_item

    if (item is None or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats or item.context.get("currently_resolving") is not True
            or type(item.stack_id) is not str or not item.stack_id
            or item.targets or item.modes or item.context.get("target_groups")
            or item.context.get("target_snapshots")):
        raise SemanticChoiceError("Expected a resolving untargeted sector activation")
    try:
        require_live_resolution_item(host, item)
        program = host.semantics.get(item.semantic_key)
        if (program is None or program.key != item.semantic_key
                or tuple(program.effects) != (op.effect(),)
                or not set(sector_program_dependencies(program)) <= set(program.capability_dependencies)):
            raise SemanticChoiceError("Changed sector activation")
        source = semantic_source_context(item, host.state.cards)
    except (StateInvariantError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if (not source.object_id or source.object_id != item.source_object_id or not source.card_ref
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        raise SemanticChoiceError("Missing original sector source identity")
    return program, source


def resolve_sector_block(host, item, effect, *, actor):
    """Called by the resolution owner only after the +1 survives the stack."""
    if effect != SectorInstruction.BLOCK.effect():
        raise SemanticChoiceError("Unexpected sector restriction")
    _, source = _resolving(host, item, actor, SectorInstruction.BLOCK)
    from ..continuous_effect_state import ResolutionEffectSource
    from ..rules.temporary_declaration_restrictions import commit_sector_block_rule

    return commit_sector_block_rule(host, source=ResolutionEffectSource(**source.to_dict()))


@dataclass(frozen=True, slots=True, kw_only=True)
class SectorQuery(SnapshotSemanticChoiceQuery):
    """Materialized afresh by the coordinator for preparation and every resume."""

    instruction: SectorInstruction
    stack_id: str
    program: str
    version: int
    controller: str
    selected: str | None
    members: frozenset[tuple[str, str, str]]

    def binding(self):
        return FrozenMap({
            **self.instruction.effect(), "player": self.controller, "stack_id": self.stack_id,
            "source": self.resolution_source.to_dict(), "program": self.program, "version": self.version,
        })


def validate_sector_decision(decision, continuation):
    """Recheck the issued prompt before the coordinator extracts its response."""
    actor = continuation.semantic_frame.controller
    if (decision.kind != "semantic.choice" or decision.role != "pilot" or decision.simultaneous
            or decision.decision_id != continuation.semantic_frame.pending_choice_id
            or decision.actors != [actor] or decision.allowed_actions != ["choose"]
            or set(decision.responses) != {actor} or set(decision.payload_by_actor) != {actor}
            or continuation.effect.get("player") != actor
            or continuation.effect.get("op") not in SECTOR_CHOICES):
        raise SemanticChoiceError("Sector response does not belong to the pending controller")
    expected = _request(continuation.stack_ref, continuation.effect).request.payload()
    if immutable_fingerprint(decision.payload_by_actor[actor]) != immutable_fingerprint(expected):
        raise SemanticChoiceError("Changed sector prompt")
    _answer(decision.responses[actor])


def _request(stack_ref, binding):
    return requested_preparation(
        prompt="Choose a sector.", choice=sector_choice(),
        public_context=FrozenMap({"stack": stack_ref, "operation": binding["op"]}),
        continuation_effect=binding,
    )


def _answer(response):
    if (not isinstance(response, Mapping) or response.get("action", "choose") != "choose"
            or set(response) - {"action", "choice_schema", "choice"}
            or type(response.get("choice")) is not str
            or response["choice"] not in {s.value for s in Sector}
            or ("choice_schema" in response and immutable_fingerprint(response["choice_schema"])
                != immutable_fingerprint(sector_choice().choice_schema()))):
        raise SemanticChoiceError("Choose exactly one sector")
    return response["choice"]


def sector_query(host, *, actor, stack_item, effect, response=None):
    """Use at _semantic_choice_query for both the original and replacement paths."""
    if effect.get("op") not in SECTOR_CHOICES:
        raise SemanticChoiceError("Expected a sector choice operation")
    op = SectorInstruction(effect["op"])
    program, source = _resolving(host, stack_item, actor, op)
    choice = None if response is None else _answer(response)
    query = SectorQuery(
        seat_order=tuple(host.seats), active_order=tuple(host.active_seats),
        resolution_source=source, instruction=op, stack_id=stack_item.stack_id,
        program=program.key, version=program.version, controller=actor, selected=choice,
        members=sector_members(host, choice) if choice is not None else frozenset(),
    )
    expected = op.effect() if choice is None else query.binding()
    if immutable_fingerprint(effect) != immutable_fingerprint(expected):
        raise SemanticChoiceError("Changed sector source or instruction")
    return query


@dataclass(frozen=True, slots=True)
class SectorSelectionHandler:
    instruction: SectorInstruction
    schema_version = 1
    requires_round_responder = True
    rule_references = ("606", "608.2d", "702.158")
    capability_dependencies = ("planeswalker.space_sculptor.sector_abilities", "state.sector.space_sculptor")
    continuation_fields = ("player", "stack_id", "source", "program", "version")
    private_data = ()
    projected_fields = ("stack", "operation")
    test_modules = ("tests.test_702_sectors",)

    def __post_init__(self):
        if type(self.instruction) is not SectorInstruction or self.instruction.value not in SECTOR_CHOICES:
            raise SemanticChoiceError("Only the two sector set effects need a choice")

    @property
    def operation(self):
        return self.instruction.value

    @property
    def handler_id(self):
        return f"choice.{self.operation}.v1"

    @property
    def replay_fixture(self):
        return self.operation.replace("_", "-")

    @property
    def mutation_path(self):
        if self.instruction is SectorInstruction.COUNTER:
            return ("counter_placement_sets.resolve_counter_placement_set",)
        return ("destruction_sets.resolve_destruction_set",)

    def prepare(self, effect, context):
        query = context.query
        if (type(query) is not SectorQuery or query.instruction is not self.instruction
                or effect != self.instruction.effect() or query.selected is not None
                or context.actor != context.stack_controller or context.actor != query.controller
                or context.semantic_program_id != query.program or context.semantic_program_version != query.version
                or context.stack_ref != query.resolution_source.stack_ref
                or context.source_ref != query.resolution_source.card_ref
                or context.source_object_id != query.resolution_source.object_id
                or context.source_logical_object_id != query.resolution_source.logical_object_id):
            raise SemanticChoiceError("Only the resolving controller chooses a sector")
        return _request(context.stack_ref, query.binding())

    def complete(self, continuation, response, query):
        frame = continuation.semantic_frame
        if (type(query) is not SectorQuery or query.instruction is not self.instruction
                or continuation.handler_id != self.handler_id or continuation.handler_version != self.schema_version
                or continuation.stack_ref != query.resolution_source.stack_ref
                or frame.stack_object != continuation.stack_ref or frame.controller != query.controller
                or frame.schema_version != 2 or frame.locals or not frame.pending_choice_id
                or frame.instruction_pointer != 0 or continuation.remaining
                or frame.semantic_program_id != query.program or frame.semantic_program_version != query.version
                or immutable_fingerprint(continuation.effect) != immutable_fingerprint(query.binding())
                or _answer(response) != query.selected):
            raise SemanticChoiceError("Sector choice no longer matches its resolving ability")
        return intent_completion(_set_intent(query))


def _set_intent(query):
    from ..affected_permanents import AffectedPermanentSetSpec, bind_creature_set
    from ..object_predicate import ObjectQuerySpec
    from ..semantic_runtime.intents import DestroyPermanentSetIntent, PlaceCountersOnSetIntent

    spec = AffectedPermanentSetSpec(query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)))
    bound = bind_creature_set(spec, selected=query.members)
    if query.instruction is SectorInstruction.COUNTER:
        return PlaceCountersOnSetIntent(
            actor=query.controller, spec=bound, source_ref=query.resolution_source.card_ref,
            counter_name="+1/+1", amount=1, reason="Put a +1/+1 counter on each creature in the chosen sector",
        )
    return DestroyPermanentSetIntent(
        actor=query.controller, spec=bound, source_ref=query.resolution_source.card_ref,
        reason="Destroy all creatures in the chosen sector",
    )
