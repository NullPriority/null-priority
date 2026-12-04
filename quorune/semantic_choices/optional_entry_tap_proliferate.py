"""Stage an optional self-tap and consume its committed transition in Rust."""

from dataclasses import dataclass, replace

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..rules.optional_entry_tap_proliferate import CAPABILITY, OPERATION, eligible_entry_tap
from ..semantic_runtime.intents import SetPermanentTappedIntent
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)

_PROLIFERATE = FrozenMap({"op": "proliferate", "proliferate_order_version": 1})


@dataclass(frozen=True, slots=True)
class OptionalEntryTapProliferateChoice:
    operation: str = OPERATION
    handler_id: str = "choice.entry.optional-self-tap-proliferate.v1"
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    rule_references: tuple[str, ...] = ("CR 118.12", "CR 603.6a", "CR 609.3", "CR 701.34a")
    continuation_fields: tuple[str, ...] = ("version", "player", "card", "incarnation")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("SetPermanentTappedIntent", "committed_tap_transition", "proliferate")
    replay_fixture: str = "optional-entry-tap-proliferate"
    test_modules: tuple[str, ...] = ("tests.test_equipped_counter_proliferate",)

    def prepare(self, effect, context):
        if context.actor != effect["player"] or context.actor != context.stack_controller:
            raise SemanticChoiceError("Optional self tap belongs to the resolving controller")
        if not eligible_entry_tap(effect, context.query):
            return SemanticChoicePreparation(None, FrozenMap(effect), auto_continue=AutoContinue("Source cannot be tapped"))
        return SemanticChoicePreparation(
            SemanticChoiceRequest("Tap the entered permanent to proliferate?",
                                  ScalarChoice(field_name="choice", legal_values=("tap", "decline"))),
            FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        choice = response.get("choice")
        if choice == "decline":
            return SemanticChoiceCompletion()
        if choice != "tap" or not eligible_entry_tap(effect, query):
            raise SemanticChoiceError("The original permanent can no longer be tapped")
        return SemanticChoiceCompletion(intents=(SetPermanentTappedIntent(
            object_ref=effect["card"], actor=effect["player"], tapped=True,
            reason="Optional self tap", logical_object_id=effect["incarnation"],
        ),))


def entry_tap_snapshot(host, source_id):
    current = host.state.cards.get(source_id)
    if current is None:
        return None
    return (current.logical_object_id, current.zone == "battlefield", current.phased_out, current.tapped)


def with_committed_entry_tap(completion, host, item, effect, before):
    after = entry_tap_snapshot(host, item.source_object_id)
    if native.committed_tap_transition(effect["incarnation"], before, after):
        return replace(completion, prepend_effects=(_PROLIFERATE,))
    return completion
