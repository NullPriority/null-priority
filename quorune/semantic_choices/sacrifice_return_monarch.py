"""One optional sacrifice followed by an automatic, occurrence-bound owner return."""

from collections.abc import Mapping
from dataclasses import dataclass
from ..delayed_object_model import PUBLIC_SACRIFICE_DESTINATIONS, decode_sacrifice_arrivals
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..fixed_effect_payment import FixedEffectPaymentSpec
from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import PublicBattlefieldController
from ..replacement.immutable import FrozenMap
from ..rules.sacrifice_return_monarch import CAPABILITY, OP, instruction
from ..semantic_runtime.zone_move_intent import SacrificeReturnMove
from ..zone_trigger_events import ZoneTransitionKind
from .fixed_effect_payment import complete_fixed_payment_cost, prepare_fixed_payment_cost
from .model import SemanticChoiceCompletion, SemanticChoiceError, automatic_preparation


def _price(actor):
    return FixedEffectPaymentSpec("sacrifice", predicate=ObjectQuerySpec(
        zones=("battlefield",), controller=actor, types_all=("creature",)))


def _eligible_arrivals(query, arrivals):
    for arrival in arrivals:
        row = query.object(arrival.reference, zones=(arrival.zone,))
        if (row is not None and row.object_id == arrival.object_id
                and row.logical_object_id == arrival.logical_object_id and row.physical_card
                and not row.token and row.owner in query.active_seats and PERMANENT_CARD_TYPES.intersection(row.types)):
            yield row.ref


@dataclass(frozen=True, slots=True)
class SacrificeReturnMonarchHandler:
    operation: str = OP
    handler_id: str = "choice.creature-sacrifice-owner-return-monarch.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.12", "400.7", "608.2c", "122.6")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "_legal_objects", "_choice_actor", "_stack_label",
                                             "stack", "selected", "arrivals")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("move_objects_simultaneously_intent", "become_monarch")
    replay_fixture: str = "sacrifice-owner-return-monarch"
    test_modules: tuple[str, ...] = ("tests.test_monarch_transition_sacrifice",)

    def prepare(self, effect, context):
        actor = context.actor
        if (actor != context.stack_controller or actor not in context.query.active_seats
                or type(effect.get("schema_version")) is not int):
            raise SemanticChoiceError("Lost the resolving controller or instruction version")
        base = instruction(actor)
        if dict(effect) == base:
            prepared = prepare_fixed_payment_cost(_price(actor), effect, context)
            if not prepared.continuation_effect.get("_legal_objects"):
                return automatic_preparation(continuation_effect=effect, reason="No eligible sacrifice")
            return prepared
        base["stack"] = context.stack_ref
        if "selected" in effect and dict(effect) == {**base, "selected": effect["selected"]}:
            selected = effect["selected"]
            if not isinstance(selected, Mapping) or set(selected) != {"ref", "logical_object_id"}:
                raise SemanticChoiceError("Missing the selected incarnation")
            row = context.query.object(selected["ref"], zones=("battlefield",))
            if (row is None or row.logical_object_id != selected["logical_object_id"] or row.controller != actor
                    or row.phased_out or row.sacrifice_prohibited or "creature" not in row.types):
                raise SemanticChoiceError("The selected sacrifice changed")
            move = SacrificeReturnMove(actor, (row.ref,), ("battlefield",), "graveyard", context.stack_label,
                transition_kind=ZoneTransitionKind.SACRIFICE, controlled_only=True,
                receipt=FrozenMap({"stack": context.stack_ref, "selected": selected}))
            return automatic_preparation(continuation_effect=effect, intent=move,
                reason="Commit selected sacrifice", committed_effects_from_result=0)
        if "arrivals" in effect and dict(effect) == {**base, "arrivals": effect["arrivals"]}:
            try:
                arrivals = decode_sacrifice_arrivals(effect["arrivals"])
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticChoiceError("Invalid public sacrifice arrivals") from exc
            refs = tuple(_eligible_arrivals(context.query, arrivals))
            moves = (SacrificeReturnMove(actor, refs, tuple(sorted(PUBLIC_SACRIFICE_DESTINATIONS)),
                "battlefield", context.stack_label, battlefield_controller=PublicBattlefieldController.OWNER,
                receipt=FrozenMap({"stack": context.stack_ref, "arrivals": effect["arrivals"]})),) if refs else ()
            return automatic_preparation(continuation_effect=effect, intents=moves,
                                         reason="Return only the committed public cards")
        raise SemanticChoiceError("Unexpected sacrifice continuation")

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get("_choice_actor")
        metadata = {"_legal_objects", "_choice_actor", "_stack_label"}
        if (actor != continuation.semantic_frame.controller or actor not in query.active_seats
                or not metadata <= set(effect) or type(effect.get("schema_version")) is not int
                or {k: v for k, v in effect.items() if k not in metadata} != instruction(actor)):
            raise SemanticChoiceError("Malformed creature payment continuation")
        paid = complete_fixed_payment_cost(_price(actor), effect, response, query)
        if not paid.intents:
            return paid
        ref, = paid.intents[0].object_refs
        selected, = (row for row in effect["_legal_objects"] if row["ref"] == ref)
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            **instruction(actor), "stack": continuation.stack_ref, "selected": selected,
        }),))
