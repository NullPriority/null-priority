"""Semantic choice handler for Ashling, the Limitless delayed end-step payment."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..replacement.immutable import FrozenMap
from ..rules.ashling_the_limitless import (
    CAPABILITY_TRIGGER,
    END_STEP_PAYMENT_COST_TEXT,
    END_STEP_PAYMENT_REQUIREMENTS,
    END_STEP_PAYMENT_HANDLER_ID,
    END_STEP_PAYMENT_OPERATION,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion


def _token_identities(effect):
    if effect["schema_version"] == 2:
        rows = ({"ref": effect.get("token_ref"), "identity": effect.get("token_identity")},)
    else:
        rows = effect.get("tokens")
        if not isinstance(rows, (tuple, list)) or not rows:
            raise SemanticChoiceError("Missing delayed token identities")
    pairs = []
    for row in rows:
        if not isinstance(row, Mapping) or set(row) != {"ref", "identity"}:
            raise SemanticChoiceError("Invalid delayed token identity")
        ref, identity = row["ref"], row["identity"]
        if type(ref) is not str or not ref or type(identity) is not str or not identity:
            raise SemanticChoiceError("Invalid delayed token identity")
        pairs.append((ref, identity))
    if len({ref for ref, _ in pairs}) != len(pairs) or len({identity for _, identity in pairs}) != len(pairs):
        raise SemanticChoiceError("Repeated delayed token identity")
    return pairs


def _token_payment(effect, actor):
    from ..fixed_effect_payment import FixedEffectPaymentSpec

    cost = effect.get("cost")
    if (effect.get("player") != actor or effect.get("pay_cost") != END_STEP_PAYMENT_COST_TEXT
            or not isinstance(cost, Mapping) or cost != END_STEP_PAYMENT_REQUIREMENTS
            or any(type(amount) is not int for amount in cost.values())
            or type(effect.get("schema_version")) is not int or effect["schema_version"] not in (2, 3)):
        raise SemanticChoiceError("Invalid delayed Elemental token payment")
    return FixedEffectPaymentSpec("mana", requirements=FrozenMap({"GENERIC": 0, "C": 0, **END_STEP_PAYMENT_REQUIREMENTS}))


def _current_tokens(effect, query):
    for ref, identity in _token_identities(effect):
        token = query.object(ref, zones=("battlefield",))
        if token is not None and not token.phased_out and token.logical_object_id == identity:
            yield token


def _decline_token_payment(effect, actor, query):
    from ..semantic_runtime.intents import MoveObjectsSimultaneouslyIntent
    from ..zone_trigger_events import ZoneTransitionKind

    refs = tuple(token.ref for token in _current_tokens(effect, query) if token.controller == actor)
    if not refs:
        return SemanticChoiceCompletion()
    return intent_completion(
        intent=MoveObjectsSimultaneouslyIntent(
            actor=actor, object_refs=refs, expected_zones=("battlefield",),
            destination="graveyard", reason=effect["_stack_label"],
            transition_kind=ZoneTransitionKind.SACRIFICE, controlled_only=True,
        ),
    )


@dataclass(frozen=True, slots=True)
class AshlingEndStepPaymentChoiceHandler:
    operation: str = END_STEP_PAYMENT_OPERATION
    handler_id: str = END_STEP_PAYMENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.7", "118.12", "701.17")
    capability_dependencies: tuple[str, ...] = (CAPABILITY_TRIGGER,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "token_ref",
        "token_name",
        "pay_cost",
        "cost",
        "token_identity",
        "tokens",
        "_choice_actor",
        "_stack_label",
        "_legal_objects",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("token_ref", "token_name", "pay_cost")
    mutation_path: tuple[str, ...] = ("battlefield", "graveyard")
    replay_fixture: str = "ashling-the-limitless-end-step-pay"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_ashling_unbound",)

    def prepare(self, effect, context):
        if effect.get("schema_version") in (2, 3):
            from .fixed_effect_payment import prepare_fixed_payment_cost

            if context.actor != context.stack_controller:
                raise SemanticChoiceError("Only the delayed trigger controller can pay")
            spec = _token_payment(effect, context.actor)
            tokens = tuple(_current_tokens(effect, context.query))
            if not tokens:
                return automatic_preparation(
                    continuation_effect=FrozenMap(effect),
                    reason="The delayed trigger's tokens are unavailable.",
                )
            prepared = prepare_fixed_payment_cost(spec, effect, context)
            subject = effect["token_name"] if len(tokens) == 1 else f"{len(tokens)} {effect['token_name']} tokens"
            prompt = f"Pay {END_STEP_PAYMENT_COST_TEXT} or sacrifice {subject}?"
            return replace(prepared, request=replace(prepared.request, prompt=prompt))
        if type(effect.get("schema_version", 1)) is not int or effect.get("schema_version", 1) != 1:
            raise SemanticChoiceError("Unsupported delayed Elemental token payment version")
        actor = effect.get("player") or context.actor
        token_ref = effect.get("token_ref")
        token_name = effect.get("token_name", "")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Ashling end-step choice requires a resolved controller seat")
        if type(token_ref) is not str or not token_ref:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="The copied Elemental token is no longer on the battlefield.",
            )
        continuation = FrozenMap({
            "op": END_STEP_PAYMENT_OPERATION,
            "schema_version": 1,
            "player": actor,
            "token_ref": token_ref,
            "token_name": token_name,
            "pay_cost": END_STEP_PAYMENT_COST_TEXT,
        })
        request = SemanticChoiceRequest(
            prompt=(
                f"Pay {END_STEP_PAYMENT_COST_TEXT} to keep {token_name or 'the token'}, "
                "or sacrifice it."
            ),
            choice=ScalarChoice(
                field_name="decision",
                value_type="str",
                legal_values=("pay", "sacrifice"),
            ),
            public_context=FrozenMap({
                "token_ref": token_ref,
                "token_name": token_name,
                "pay_cost": END_STEP_PAYMENT_COST_TEXT,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        if eff.get("schema_version") in (2, 3):
            from .fixed_effect_payment import complete_fixed_payment_cost

            actor = continuation.semantic_frame.controller
            spec = _token_payment(eff, actor)
            if eff.get("_choice_actor") != actor or eff.get("_legal_objects"):
                raise SemanticChoiceError("Invalid delayed payment continuation")
            result = complete_fixed_payment_cost(spec, eff, response, query)
            return result if result.intents else _decline_token_payment(eff, actor, query)
        if type(eff.get("schema_version", 1)) is not int or eff.get("schema_version", 1) != 1:
            raise SemanticChoiceError("Unsupported delayed Elemental token payment version")
        decision = response.get("decision")
        if decision not in ("pay", "sacrifice"):
            raise SemanticChoiceError("Must choose 'pay' or 'sacrifice' for Ashling's token")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": END_STEP_PAYMENT_OPERATION,
                    "player": eff["player"],
                    "token_ref": eff["token_ref"],
                    "accept_pay": decision == "pay",
                    "pay_cost": eff["pay_cost"],
                }),
            )
        )
