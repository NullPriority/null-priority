"""One simultaneous reveal, followed by an optional edit from its unique winner."""

from collections import Counter
from dataclasses import dataclass

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..rules.stack_target_change_shapes import GREATEST_REVEAL_DEPENDENCIES
from ..selection.copy_targets import (
    TargetChange, materialize_optional_stack_target_change, prepare_copy_targets, stack_target_slots,
)
from ..semantic_runtime.intents import RetargetStackItemIntent, RevealEachLibraryTopIntent
from ..stack_target_change_model import GREATEST_REVEAL_FIELD, GREATEST_REVEAL_OP, GreatestRevealTargetChange
from ..target_source import stack_targeting_source
from .model import (
    SemanticChoiceCompletion, SemanticChoiceError, TargetAssignmentChoice, automatic_preparation,
    intent_completion, requested_preparation,
)


def materialize_greatest_reveal_targets(host, effect, response):
    """Share the fixed-slot public plan, but require CR 115.7's change semantics."""
    if "player" not in effect:
        return {}, {}
    bundle, _ = materialize_optional_stack_target_change(host, effect, None)
    if not bundle:
        return {}, {}
    item = next(row for row in host.state.stack if row.ref == effect["stack"])
    key = f"{item.controller}:{item.ref}"
    public = bundle[key]["public"]
    public["globally_distinct"] = True
    schema, _, announced = stack_target_slots(item, bundle[key]["authoritative"])
    bundle[key]["announced"] = announced
    snapshots = item.context.get("target_snapshots", {})
    bundle[key]["alternatives"] = any(
        TargetChange.ANY.different(host, prior, snapshots[prior], ref)
        for group in public["groups"]
        for prior in item.context.get("target_groups", {}).get(group["id"], announced)
        for ref in group["legal_refs"]
    )
    if not response or response.get("targets") is None:
        return bundle, {}
    assignment = prepare_copy_targets(
        host, actor=item.controller, schema=schema, modes=item.modes, source_ref=host._stack_source_ref(item),
        original_targets=announced, original_groups=item.context.get("target_groups", {}),
        original_snapshots=snapshots, submitted=response["targets"],
        acting_source=stack_targeting_source(host, item, phased_out_lki=True), change=TargetChange.ANY,
    )
    if item.ref in assignment.targets:
        raise GameRuleError("A stack object cannot target itself")
    # Preserve existing repetitions, forbid increasing their multiplicity.
    prior_counts = Counter(announced)
    if any(count > max(1, prior_counts[ref]) for ref, count in Counter(assignment.targets).items()):
        raise GameRuleError("A change cannot make a subject targeted more than once")
    return bundle, {key: {
        "targets": assignment.targets, "groups": assignment.groups, "snapshots": assignment.snapshots,
    }}


def _assignment(target):
    return FrozenMap({
        "targets": target.targets, "target_groups": target.target_groups,
        "target_snapshots": target.target_snapshots, "controller": target.controller,
    })


def _require_winner(effect):
    try:
        spec = GreatestRevealTargetChange(effect["stack"], effect["excluded_name"])
        receipt = spec.committed(effect["reveals"])
        if receipt.effects != (FrozenMap(effect),):
            raise ValueError("The target-change offer does not match the revealed winner")
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError("Malformed target-change reveal receipt") from exc


@dataclass(frozen=True, slots=True)
class GreatestRevealTargetChangeHandler:
    operation: str = GREATEST_REVEAL_OP
    handler_id: str = "choice.stack.greatest-reveal-target-change.v1"
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("CR 115.7", "CR 603.3", "CR 608.2d", "CR 701.16")
    capability_dependencies: tuple[str, ...] = GREATEST_REVEAL_DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "stack", "excluded_name", GREATEST_REVEAL_FIELD, "player", "reveals", "_prior_assignment", "_target_schema",
    )
    private_data: tuple[str, ...] = ("target assignment before commitment",)
    projected_fields: tuple[str, ...] = ("prompt", "target_stack", "default_targets", "target_schema")
    mutation_path: tuple[str, ...] = ("RevealEachLibraryTopIntent", "RetargetStackItemIntent")
    replay_fixture: str = "greatest-reveal-target-change"
    test_modules: tuple[str, ...] = ("tests.test_optional_stack_target_changes",)

    def prepare(self, effect, context):
        if "player" not in effect:
            spec = GreatestRevealTargetChange(effect.get("stack"), effect.get("excluded_name"))
            if (type(effect.get(GREATEST_REVEAL_FIELD)) is not int
                    or dict(effect) != spec.effect or context.actor != context.stack_controller):
                raise SemanticChoiceError("Invalid public library reveal")
            return automatic_preparation(
                reason="Reveal each current top before comparing mana values.",
                continuation_effect=FrozenMap(effect),
                intent=RevealEachLibraryTopIntent(context.actor, context.stack_label, spec),
                committed_effects_from_result=0,
            )
        _require_winner(effect)
        if effect["player"] != context.actor:
            raise SemanticChoiceError("Only the revealing winner may change targets")
        target = context.query.stack_object(effect["stack"], exclude_ref=context.stack_ref)
        bundle = target and context.query.stack_target_schema(target.ref, actor=target.controller)
        if not bundle or not bundle["alternatives"] or context.actor not in context.query.active_seats:
            return automatic_preparation(reason="No available target change", continuation_effect=FrozenMap(effect))
        defaults = tuple(bundle["announced"])
        return requested_preparation(
            prompt="Change any targets, or keep them all.",
            choice=TargetAssignmentChoice(
                target_schema=FrozenMap(bundle["public"]), default_targets=defaults,
                optional=True, may_retain_each_default=True,
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": self.operation, "target_stack": target.ref,
                "default_targets": defaults, "default_target_groups": target.target_groups,
                "target_schema": bundle["public"],
            }),
            continuation_effect=FrozenMap({
                **effect, "_prior_assignment": _assignment(target), "_target_schema": bundle["authoritative"],
            }),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        _require_winner({k: v for k, v in effect.items() if k not in {"_prior_assignment", "_target_schema"}})
        if set(response) - {"action", "action_id", "choice_schema", "targets"}:
            raise SemanticChoiceError("Only the target assignment may change")
        if effect["player"] not in query.active_seats:
            return SemanticChoiceCompletion()
        target = query.stack_object(effect["stack"], exclude_ref=continuation.stack_ref)
        if target is None or _assignment(target) != effect["_prior_assignment"]:
            raise SemanticChoiceError("The original target assignment changed")
        bundle = query.stack_target_schema(target.ref, actor=target.controller)
        if not bundle or bundle["authoritative"] != effect["_target_schema"]:
            raise SemanticChoiceError("Target authority changed during the offer")
        if response.get("targets") is None:
            return SemanticChoiceCompletion()
        targets, groups = query.validate_stack_targets(
            target.ref, response["targets"], actor=target.controller, target_schema=effect["_target_schema"],
        )
        snapshots = FrozenMap(query.copied_target_snapshots(target.ref, actor=target.controller))
        if targets == target.targets and FrozenMap(groups) == target.target_groups and snapshots == target.target_snapshots:
            return SemanticChoiceCompletion()
        return intent_completion(RetargetStackItemIntent(
            actor=effect["player"], target_stack_ref=target.ref, source_stack_ref=continuation.stack_ref,
            targets=targets, target_groups=FrozenMap(groups), target_snapshots=snapshots,
            excluded_name=effect["excluded_name"], prior_assignment=effect["_prior_assignment"],
        ))
