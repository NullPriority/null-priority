"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-19`` (``p2-sb-79``).

1. ``TravelThroughCaradhrasVoteChoiceHandler`` — Council's dilemma non-secret
   vote (``redhorn_pass`` or ``mines_of_moria``) starting with the spell's
   controller, followed by:
   - searching controller's library for up to ``redhorn_votes`` basic land
     cards to put onto the battlefield tapped (then shuffling), and
   - returning ``min(mines_votes, graveyard_size)`` cards from controller's
     graveyard to hand.
2. ``AzorsGatewayChoiceHandler`` — draws a card (preparation intent on first
   step), then asks controller to exile a card from their hand (linked to
   Azor's Gateway's logical incarnation). If 5+ different mana values are
   exiled with Azor's Gateway, controller gains 5 life, untaps it, and
   transforms it into Sanctum of the Sun.
3. ``SanctumOfTheSunManaChoiceHandler`` — asks controller to choose a color
   (``W``, ``U``, ``B``, ``R``, ``G``) and adds X mana of that color where X
   is controller's life total.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_19_runtime import (
    AZORS_GATEWAY_DEPS,
    AZORS_GATEWAY_HANDLER_ID,
    AZORS_GATEWAY_NAME,
    AZORS_GATEWAY_OP,
    SANCTUM_OF_THE_SUN_COLORS,
    SANCTUM_OF_THE_SUN_DEPS,
    SANCTUM_OF_THE_SUN_HANDLER_ID,
    SANCTUM_OF_THE_SUN_NAME,
    SANCTUM_OF_THE_SUN_OP,
    TRAVEL_THROUGH_CARADHRAS_NAME,
    TRAVEL_THROUGH_CARADHRAS_VOTE_DEPS,
    TRAVEL_THROUGH_CARADHRAS_VOTE_HANDLER_ID,
    TRAVEL_THROUGH_CARADHRAS_VOTE_OP,
    TRAVEL_THROUGH_CARADHRAS_VOTE_OPTIONS,
    AzorsGatewayDrawIntent,
    AzorsGatewayExileResolveIntent,
    SanctumOfTheSunManaIntent,
    TravelThroughCaradhrasNoopIntent,
    TravelThroughCaradhrasReturnIntent,
    TravelThroughCaradhrasSearchIntent,
    apnap_order,
    tally_caradhras_votes,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_vote_value(response: Any) -> str:
    if isinstance(response, Mapping):
        raw = response.get("vote")
    else:
        raw = getattr(response, "value", None)
        if raw is None and hasattr(response, "values"):
            vals = getattr(response, "values")
            if isinstance(vals, Mapping):
                raw = vals.get("vote")
    if not isinstance(raw, str):
        raise SemanticChoiceError("Vote response must be 'redhorn_pass' or 'mines_of_moria'")
    val = raw.strip().casefold().replace(" ", "_")
    if val not in TRAVEL_THROUGH_CARADHRAS_VOTE_OPTIONS:
        raise SemanticChoiceError(f"Illegal Travel Through Caradhras vote: {raw!r}")
    return val


def _extract_color_value(response: Any) -> str:
    if isinstance(response, Mapping):
        raw = response.get("color")
    else:
        raw = getattr(response, "value", None)
        if raw is None and hasattr(response, "values"):
            vals = getattr(response, "values")
            if isinstance(vals, Mapping):
                raw = vals.get("color")
    if not isinstance(raw, str):
        raise SemanticChoiceError("Color response must be one of W, U, B, R, G")
    val = raw.strip().upper()
    if val not in SANCTUM_OF_THE_SUN_COLORS:
        raise SemanticChoiceError(f"Illegal Sanctum of the Sun color: {raw!r}")
    return val


def _extract_selected_refs(response: Any) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("objects") or response.get("selected_refs") or ()
    else:
        raw = getattr(response, "selected_refs", ()) or ()
    return tuple(str(r) for r in raw)


def _is_basic_land_view(view: Any) -> bool:
    supertypes = getattr(view, "supertypes", None) or ()
    types = getattr(view, "types", None) or ()
    has_basic = any(str(s).casefold() == "basic" for s in supertypes)
    has_land = any(str(t).casefold() == "land" for t in types)
    return has_basic and has_land


@dataclass(frozen=True, slots=True)
class TravelThroughCaradhrasVoteChoiceHandler:
    requires_round_responder: bool = True
    operation: str = TRAVEL_THROUGH_CARADHRAS_VOTE_OP
    handler_id: str = TRAVEL_THROUGH_CARADHRAS_VOTE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.38", "701.19", "701.20", "608.2c")
    capability_dependencies: tuple[str, ...] = TRAVEL_THROUGH_CARADHRAS_VOTE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_19_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "_stage",
        "_order",
        "_ballots",
    )
    private_data: tuple[str, ...] = ("library_basic_land_refs",)
    projected_fields: tuple[str, ...] = ("prompt", "ballots", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "TravelThroughCaradhrasNoopIntent",
        "TravelThroughCaradhrasSearchIntent",
        "TravelThroughCaradhrasReturnIntent",
    )
    replay_fixture: str = "travel-through-caradhras-councils-dilemma"

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        stage = str(effect.get("_stage") or "vote")
        order = tuple(str(s) for s in (effect.get("_order") or ()))
        ballots = tuple((str(s), str(v)) for s, v in (effect.get("_ballots") or ()))
        counts = tally_caradhras_votes(ballots)
        redhorn_votes = counts["redhorn_pass"]
        mines_votes = counts["mines_of_moria"]

        base_cont = {
            "op": self.operation,
            "p2_b3_19_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "_order": order,
            "_ballots": ballots,
        }

        if stage == "search_basic_lands":
            if context.actor != controller:
                raise SemanticChoiceError(f"Expected controller {controller!r} to search library")
            basic_views = [
                v for v in context.query.objects(zones=("library",), owner=controller)
                if _is_basic_land_view(v)
            ]
            legal_refs = tuple(str(v.ref) for v in basic_views)
            max_pick = min(redhorn_votes, len(legal_refs))
            if max_pick <= 0:
                prepend = (
                    (FrozenMap({**base_cont, "_stage": "return_graveyard"}),)
                    if mines_votes > 0
                    else ()
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({**base_cont, "_stage": "search_basic_lands"}),
                    preparation_intents=(
                        TravelThroughCaradhrasSearchIntent(
                            actor=controller,
                            stack_ref=stack_ref,
                            selected_refs=(),
                            redhorn_votes=redhorn_votes,
                            mines_votes=mines_votes,
                            reason=TRAVEL_THROUGH_CARADHRAS_NAME,
                        ),
                    ),
                    prepend_effects=prepend,
                    auto_continue=AutoContinue(reason="No basic lands in library; shuffle only"),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"Search your library for up to {redhorn_votes} basic land card(s) "
                        "to put onto the battlefield tapped, then shuffle."
                    ),
                    choice=ObjectChoice(
                        field_name="objects",
                        legal_refs=legal_refs,
                        zones=("library",),
                        minimum=0,
                        maximum=max_pick,
                        visibility="actor_private",
                        owner_relation="actor",
                        controller_relation="any",
                    ),
                    public_context=FrozenMap({
                        "stack": stack_ref,
                        "operation": self.operation,
                        "stage": "search_basic_lands",
                        "redhorn_votes": redhorn_votes,
                        "mines_votes": mines_votes,
                    }),
                ),
                continuation_effect=FrozenMap({**base_cont, "_stage": "search_basic_lands"}),
            )

        if stage == "return_graveyard":
            if context.actor != controller:
                raise SemanticChoiceError(f"Expected controller {controller!r} to return graveyard cards")
            gy_views = context.query.objects(zones=("graveyard",), owner=controller)
            legal_refs = tuple(str(v.ref) for v in gy_views)
            exact_pick = min(mines_votes, len(legal_refs))
            if exact_pick <= 0:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({**base_cont, "_stage": "return_graveyard"}),
                    preparation_intents=(
                        TravelThroughCaradhrasReturnIntent(
                            actor=controller,
                            stack_ref=stack_ref,
                            selected_refs=(),
                            redhorn_votes=redhorn_votes,
                            mines_votes=mines_votes,
                            reason=TRAVEL_THROUGH_CARADHRAS_NAME,
                        ),
                    ),
                    auto_continue=AutoContinue(reason="No cards in graveyard to return"),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"Choose {exact_pick} card(s) in your graveyard to return to your hand."
                    ),
                    choice=ObjectChoice(
                        field_name="objects",
                        legal_refs=legal_refs,
                        zones=("graveyard",),
                        minimum=exact_pick,
                        maximum=exact_pick,
                        visibility="public",
                        owner_relation="actor",
                        controller_relation="any",
                    ),
                    public_context=FrozenMap({
                        "stack": stack_ref,
                        "operation": self.operation,
                        "stage": "return_graveyard",
                        "redhorn_votes": redhorn_votes,
                        "mines_votes": mines_votes,
                    }),
                ),
                continuation_effect=FrozenMap({**base_cont, "_stage": "return_graveyard"}),
            )

        # Default stage: "vote"
        active_seats = tuple(str(s) for s in context.query.active_seats)
        if not order:
            order = apnap_order(active_seats, controller)
        if not order or controller not in active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**base_cont, "_order": order, "_stage": "vote"}),
                preparation_intents=(TravelThroughCaradhrasNoopIntent(actor=controller, stack_ref=stack_ref),),
                auto_continue=AutoContinue(reason="No active voters available"),
            )
        if len(ballots) >= len(order):
            raise SemanticChoiceError("All players have already voted for Travel Through Caradhras")
        next_voter = order[len(ballots)]
        if context.actor != next_voter:
            raise SemanticChoiceError(f"Expected voter {next_voter!r}, got {context.actor!r}")

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Council's dilemma — vote for Redhorn Pass or Mines of Moria.",
                choice=ScalarChoice(
                    field_name="vote",
                    legal_values=TRAVEL_THROUGH_CARADHRAS_VOTE_OPTIONS,
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "stack": stack_ref,
                    "operation": self.operation,
                    "voter": next_voter,
                    "ballots": ballots,
                }),
            ),
            continuation_effect=FrozenMap({**base_cont, "_order": order, "_stage": "vote"}),
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])
        stage = str(effect.get("_stage") or "vote")
        order = tuple(str(s) for s in effect.get("_order", ()))
        ballots = tuple((str(s), str(v)) for s, v in effect.get("_ballots", ()))
        base_cont = {
            "op": self.operation,
            "p2_b3_19_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
            "_order": order,
            "_ballots": ballots,
        }

        if stage == "search_basic_lands":
            counts = tally_caradhras_votes(ballots)
            selected = _extract_selected_refs(response)
            if len(selected) > counts["redhorn_pass"]:
                raise SemanticChoiceError(
                    f"Cannot choose more than {counts['redhorn_pass']} basic land card(s)"
                )
            prepend = (
                (FrozenMap({**base_cont, "_stage": "return_graveyard"}),)
                if counts["mines_of_moria"] > 0
                else ()
            )
            return SemanticChoiceCompletion(
                intents=(
                    TravelThroughCaradhrasSearchIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        selected_refs=selected,
                        redhorn_votes=counts["redhorn_pass"],
                        mines_votes=counts["mines_of_moria"],
                        reason=TRAVEL_THROUGH_CARADHRAS_NAME,
                    ),
                ),
                prepend_effects=prepend,
            )

        if stage == "return_graveyard":
            counts = tally_caradhras_votes(ballots)
            selected = _extract_selected_refs(response)
            return SemanticChoiceCompletion(
                intents=(
                    TravelThroughCaradhrasReturnIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        selected_refs=selected,
                        redhorn_votes=counts["redhorn_pass"],
                        mines_votes=counts["mines_of_moria"],
                        reason=TRAVEL_THROUGH_CARADHRAS_NAME,
                    ),
                ),
            )

        # Stage == "vote"
        voter = order[len(ballots)]
        vote_val = _extract_vote_value(response)
        updated_ballots = (*ballots, (voter, vote_val))

        if len(updated_ballots) < len(order):
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap({
                        **base_cont,
                        "_ballots": updated_ballots,
                        "_stage": "vote",
                    }),
                ),
            )

        counts = tally_caradhras_votes(updated_ballots)
        if counts["redhorn_pass"] > 0:
            next_stage = "search_basic_lands"
        elif counts["mines_of_moria"] > 0:
            next_stage = "return_graveyard"
        else:
            return SemanticChoiceCompletion(
                intents=(TravelThroughCaradhrasNoopIntent(actor=controller, stack_ref=stack_ref),),
            )

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap({
                    **base_cont,
                    "_ballots": updated_ballots,
                    "_stage": next_stage,
                }),
            ),
        )


@dataclass(frozen=True, slots=True)
class AzorsGatewayChoiceHandler:
    requires_round_responder: bool = False
    operation: str = AZORS_GATEWAY_OP
    handler_id: str = AZORS_GATEWAY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602", "607.2a", "701.28", "121")
    capability_dependencies: tuple[str, ...] = AZORS_GATEWAY_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_19_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "_stage",
    )
    private_data: tuple[str, ...] = ("hand_refs",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "AzorsGatewayDrawIntent",
        "AzorsGatewayExileResolveIntent",
    )
    replay_fixture: str = "azors-gateway-draw-exile-transform"

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        source_oid = str(effect.get("source_object_id") or "")
        source_lid = str(effect.get("source_logical_object_id") or "")
        stage = str(effect.get("_stage") or "draw")

        if stage == "draw":
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_19_version": 1,
                "controller": controller,
                "stack_ref": stack_ref,
                "source_object_id": source_oid,
                "source_logical_object_id": source_lid,
                "_stage": "exile_hand",
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=next_effect,
                preparation_intents=(
                    AzorsGatewayDrawIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        reason=AZORS_GATEWAY_NAME,
                    ),
                ),
                prepend_effects=(next_effect,),
                auto_continue=AutoContinue(reason="Azor's Gateway draws a card before exiling from hand"),
            )

        # Stage == "exile_hand"
        hand_views = context.query.objects(zones=("hand",), owner=controller)
        legal_refs = tuple(str(v.ref) for v in hand_views)
        continuation = FrozenMap({
            "op": self.operation,
            "p2_b3_19_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
            "_stage": "exile_hand",
        })
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(
                    AzorsGatewayExileResolveIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        exiled_ref=None,
                        reason=AZORS_GATEWAY_NAME,
                    ),
                ),
                auto_continue=AutoContinue(reason="No cards in hand to exile"),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Exile a card from your hand with Azor's Gateway.",
                choice=ObjectChoice(
                    field_name="objects",
                    legal_refs=legal_refs,
                    zones=("hand",),
                    minimum=1,
                    maximum=1,
                    visibility="actor_private",
                    owner_relation="actor",
                    controller_relation="any",
                ),
                public_context=FrozenMap({
                    "stack": stack_ref,
                    "operation": self.operation,
                    "stage": "exile_hand",
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])
        source_oid = str(effect.get("source_object_id") or "")
        source_lid = str(effect.get("source_logical_object_id") or "")
        selected = _extract_selected_refs(response)
        if len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one card from your hand to exile")
        return SemanticChoiceCompletion(
            intents=(
                AzorsGatewayExileResolveIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    source_object_id=source_oid,
                    source_logical_object_id=source_lid,
                    exiled_ref=selected[0],
                    reason=AZORS_GATEWAY_NAME,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class SanctumOfTheSunManaChoiceHandler:
    requires_round_responder: bool = False
    operation: str = SANCTUM_OF_THE_SUN_OP
    handler_id: str = SANCTUM_OF_THE_SUN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("605.1a", "106")
    capability_dependencies: tuple[str, ...] = SANCTUM_OF_THE_SUN_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_19_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("SanctumOfTheSunManaIntent",)
    replay_fixture: str = "sanctum-of-the-sun-life-mana"

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        source_oid = str(effect.get("source_object_id") or "")
        source_lid = str(effect.get("source_logical_object_id") or "")
        continuation = FrozenMap({
            "op": self.operation,
            "p2_b3_19_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a color of mana to add equal to your life total.",
                choice=ScalarChoice(
                    field_name="color",
                    legal_values=SANCTUM_OF_THE_SUN_COLORS,
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "stack": stack_ref,
                    "operation": self.operation,
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation: Any, response: Any, query: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])
        source_oid = str(effect.get("source_object_id") or "")
        color = _extract_color_value(response)
        return SemanticChoiceCompletion(
            intents=(
                SanctumOfTheSunManaIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    source_object_id=source_oid,
                    color=color,
                    reason=SANCTUM_OF_THE_SUN_NAME,
                ),
            ),
        )


P2_B3_19_CHOICE_HANDLERS: tuple[Any, ...] = (
    TravelThroughCaradhrasVoteChoiceHandler(),
    AzorsGatewayChoiceHandler(),
    SanctumOfTheSunManaChoiceHandler(),
)

__all__ = [
    "AzorsGatewayChoiceHandler",
    "P2_B3_19_CHOICE_HANDLERS",
    "SanctumOfTheSunManaChoiceHandler",
    "TravelThroughCaradhrasVoteChoiceHandler",
]
