from __future__ import annotations

"""Choose a private incarnation-pinned set, then resume one atomic entry effect."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..object_query import object_matches_query
from ..private_hand_entry_model import (
    PRIVATE_HAND_COLLECTION_CAPABILITY, PRIVATE_HAND_COLLECTION_OPERATION,
    SELECTED_HAND_ENTRY_OPERATION, decode_private_hand_collection,
)
from ..replacement.immutable import FrozenMap
from .context import SemanticChoiceContext, SemanticChoiceQuery
from .model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from .model import automatic_preparation, requested_preparation


_PAYMENT = "_private_entry_payment"


def private_hand_life_facts(host, actor, effect, rows, item):
    """Quote optional entry costs from the actor's hand only for a resolving attack."""
    if (effect.get("op") != PRIVATE_HAND_COLLECTION_OPERATION
            or not isinstance(effect.get("selection"), Mapping)
            or "resolving_attack" not in effect["selection"]):
        return {}
    from ..life_state import available_life_for_payment
    from ..rules.communicator_attack import validate_attack_selection
    from ..semantic_runtime.zone_replacements import typed_entry_life_payment_amount

    try:
        spec = validate_attack_selection(item, actor, effect["selection"])
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    costs = {}
    for row in rows:
        if row.owner != actor or row.zone != "hand" or not object_matches_query(row, spec.query):
            continue
        card = host.state.cards[row.object_id]
        record = host.card_record(card)
        if record is not None:
            front = str(record.faces[0].get("name") or "") if record.faces else None
            amount = typed_entry_life_payment_amount(host, record, card=card, prospective_name=front)
            if amount:
                costs[row.ref] = amount
    return {"land_entry_life_options": costs, "land_entry_life_budget": available_life_for_payment(host, actor)}


def _next_payment(selected, paid, start, query):
    costs = query.land_entry_life_options
    if (type(start) is not int or not 0 <= start <= len(selected)
            or len(paid) != len(set(paid)) or any(ref not in selected[:start] or ref not in costs for ref in paid)):
        raise SemanticChoiceError("The selected entry payments lost their original land group")
    budget = query.land_entry_life_budget - sum(costs[ref] for ref in paid)
    if budget < 0:
        raise SemanticChoiceError("Insufficient life for the selected lands")
    return next(((index, cost) for index in range(start, len(selected))
                 if 0 < (cost := costs.get(selected[index], 0)) <= budget), None)


@dataclass(frozen=True, slots=True)
class PrivateHandCollectionHandler:
    operation: str = PRIVATE_HAND_COLLECTION_OPERATION
    handler_id: str = "choice.object.private-hand-collection.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "603.6a", "608.2c", "608.2d")
    capability_dependencies: tuple[str, ...] = (PRIVATE_HAND_COLLECTION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "selection", "_choice_actor", "_legal_identities", _PAYMENT)
    private_data: tuple[str, ...] = ("actor hand", "eligible hand identities")
    projected_fields: tuple[str, ...] = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("sealed selected hand-entry effect", "ZoneTransitionOwner.move_cards_simultaneously")
    replay_fixture: str = "private-hand-collection"
    test_modules: tuple[str, ...] = ("tests.test_private_hand_collections",)

    def prepare(self, effect: Mapping[str, Any], context: SemanticChoiceContext) -> SemanticChoicePreparation:
        try:
            original = {key: value for key, value in effect.items() if key != _PAYMENT}
            spec = decode_private_hand_collection(original, actor=context.actor)
            if spec.resolving_attack is not None and (
                    context.actor != context.stack_controller
                    or spec.resolving_attack != (context.actor, context.stack_ref, context.semantic_program_id)):
                raise ValueError("The land limit belongs to a different attack")
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if _PAYMENT in effect:
            payment = effect[_PAYMENT]
            if (spec.resolving_attack is None or not isinstance(payment, Mapping)
                    or set(payment) != {"selected", "paid", "start", "step"}):
                raise SemanticChoiceError("Entry payments require a selected attack land group")
            selected = tuple(sorted(payment["selected"]))
            step = _next_payment(selected, payment["paid"], payment["start"], context.query)
            if step is None or step != tuple(payment["step"]):
                raise SemanticChoiceError("The current land-entry price changed")
            index, amount = step
            ref = selected[index]
            row = context.query.object(ref, zones=("hand",))
            if row is None or row.owner != context.actor or row.logical_object_id != payment["selected"][ref]:
                raise SemanticChoiceError("The selected land changed before its payment")
            return requested_preparation(
                prompt=f"Pay {amount} life as {row.printed_name} enters tapped?",
                choice=ScalarChoice("pay", (True, False)),
                public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation}),
                continuation_effect=FrozenMap({**effect, "_choice_actor": context.actor,
                                               "_legal_identities": payment["selected"]}),
            )
        rows = tuple(sorted(
            (row for row in context.query.objects(zones=("hand",), owner=context.actor)
             if object_matches_query(row, spec.query)), key=lambda row: row.ref,
        ))
        if not rows:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason="no matching hand cards",
            )
        maximum = len(rows) if spec.maximum is None else min(spec.maximum, len(rows))
        limits = spec.card_type_limits(rows)
        prompt = (
            "Choose up to one creature card and up to one land card from your hand to put onto the battlefield together."
            if limits else "Choose cards from your hand to put onto the battlefield together."
        )
        return requested_preparation(
            prompt=prompt,
            choice=ObjectChoice(field_name="cards", legal_refs=tuple(row.ref for row in rows),
                zones=("hand",), minimum=0, maximum=maximum, optional=True,
                visibility="actor_private", owner_relation="actor", predicates=FrozenMap(spec.query.canonical_dict()),
                schema_extras=FrozenMap({"subset_maxima": limits} if limits else {})),
            public_context=FrozenMap({"stack": context.stack_ref, "operation": self.operation,
                "objects": [{"id": row.ref, "name": row.printed_name} for row in rows]}),
            continuation_effect=FrozenMap({**dict(effect), "_choice_actor": context.actor,
                "_legal_identities": {row.ref: row.logical_object_id for row in rows}}),
        )

    def complete(self, continuation: SemanticChoiceContinuation, response: Mapping[str, Any],
                 query: SemanticChoiceQuery) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_choice_actor")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Private hand collection actor is missing")
        try:
            spec = decode_private_hand_collection(
                {key: effect[key] for key in ("op", "player", "selection")}, actor=actor)
            frame = continuation.semantic_frame
            if spec.resolving_attack is not None and (
                    actor != frame.controller or frame.stack_object != continuation.stack_ref
                    or spec.resolving_attack != (actor, continuation.stack_ref, frame.semantic_program_id)):
                raise ValueError("The land limit lost its resolving attack")
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        payment = effect.get(_PAYMENT)
        selected = tuple(sorted(payment["selected"])) if payment else response.get("cards", ())
        identities = effect.get("_legal_identities")
        if (not isinstance(selected, (list, tuple)) or isinstance(selected, str)
                or any(type(ref) is not str or not ref for ref in selected)
                or len(selected) != len(set(selected))
                or spec.maximum is not None and len(selected) > spec.maximum
                or not isinstance(identities, Mapping)
                or any(type(ref) is not str or not ref or type(identity) is not str or not identity
                       for ref, identity in identities.items())
                or any(ref not in identities for ref in selected)):
            raise SemanticChoiceError("Selected hand collection is outside its authoritative choices")
        selected_rows = []
        for ref in selected:
            row = query.object(ref, zones=("hand",))
            if (row is None or row.owner != actor or row.logical_object_id != identities[ref]
                    or not object_matches_query(row, spec.query)):
                raise SemanticChoiceError("Selected hand card changed its incarnation or predicate")
            selected_rows.append(row)
        if any(len(group["refs"]) > group["maximum"] for group in spec.card_type_limits(selected_rows)):
            raise SemanticChoiceError("Selected hand cards must fit distinct creature and land slots")
        if not selected:
            return SemanticChoiceCompletion()
        paid, start = (), 0
        if spec.resolving_attack is not None:
            selected = tuple(sorted(selected))
            if payment is not None:
                paid, start = tuple(payment["paid"]), payment["start"]
                step = _next_payment(selected, paid, start, query)
                if (step is None or step != tuple(payment["step"]) or payment["selected"] != identities
                        or type(response.get("pay")) is not bool):
                    raise SemanticChoiceError("The response does not match this land's entry cost")
                index, _ = step
                if response["pay"]:
                    paid = (*paid, selected[index])
                start = index + 1
            step = _next_payment(selected, paid, start, query)
            if step is not None:
                return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
                    "op": self.operation, "player": actor, "selection": spec.to_dict(),
                    _PAYMENT: {"selected": {ref: identities[ref] for ref in selected},
                               "paid": paid, "start": start, "step": step},
                }),))
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap({
            "op": SELECTED_HAND_ENTRY_OPERATION, "player": actor, "selection": spec.to_dict(),
            **({"_entry_life_payment_refs": paid} if paid else {}),
            "selected": {ref: identities[ref] for ref in sorted(selected)},
        }),))
