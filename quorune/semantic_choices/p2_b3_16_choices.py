"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-76``
(``p2-b3-16``).

1. ``PleaForPowerWillOfTheCouncilChoiceHandler`` — sequential public Will of
   the council vote (``time`` or ``knowledge``) starting with controller in
   APNAP order. If ``time`` gets strictly more votes, schedules an extra turn
   for the controller. If ``knowledge`` gets more votes or the vote is tied,
   controller draws three cards.
2. ``SailIntoTheWestWillOfTheCouncilChoiceHandler`` — sequential public Will of
   the council vote (``return`` or ``embark``) starting with controller in
   APNAP order.
   - If ``return`` gets strictly more votes: each player in APNAP order may
     return up to two cards from their graveyard to their hand, then controller
     exiles Sail into the West.
   - If ``embark`` gets more votes or the vote is tied: each player in APNAP
     order may choose to discard their hand and draw seven cards (and Sail into
     the West resolves to the graveyard normally).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_16_runtime import (
    PLEA_FOR_POWER_CAPABILITY,
    PLEA_FOR_POWER_DEPS,
    PLEA_FOR_POWER_HANDLER_ID,
    PLEA_FOR_POWER_NAME,
    PLEA_FOR_POWER_OP,
    PLEA_FOR_POWER_VOTE_OPTIONS,
    PleaForPowerDrawIntent,
    PleaForPowerExtraTurnIntent,
    PleaForPowerVoteNoopIntent,
    SAIL_EMBARK_CHOICES,
    SAIL_INTO_THE_WEST_CAPABILITY,
    SAIL_INTO_THE_WEST_DEPS,
    SAIL_INTO_THE_WEST_HANDLER_ID,
    SAIL_INTO_THE_WEST_NAME,
    SAIL_INTO_THE_WEST_OP,
    SAIL_INTO_THE_WEST_VOTE_OPTIONS,
    SailEmbarkChoiceIntent,
    SailExileSelfIntent,
    SailReturnGraveyardIntent,
    SailVoteNoopIntent,
    apnap_order,
    plea_outcome,
    sail_outcome,
    tally_plea_votes,
    tally_sail_votes,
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


def _extract_vote_value(response: Any, legal_values: tuple[str, ...], card_name: str) -> str:
    if isinstance(response, Mapping):
        raw = response.get("vote")
    else:
        raw = getattr(response, "value", None)
        if raw is None and hasattr(response, "values"):
            vals = getattr(response, "values")
            if isinstance(vals, Mapping):
                raw = vals.get("vote")
    if not isinstance(raw, str):
        raise SemanticChoiceError(f"{card_name} vote must be one of {legal_values}")
    val = raw.strip().casefold()
    if val not in legal_values:
        raise SemanticChoiceError(f"Illegal {card_name} vote choice: {raw!r}")
    return val


def _graveyard_candidates(query: Any, seat: str) -> dict[str, str]:
    rows = query.objects(zones=("graveyard",), owner=seat)
    out: dict[str, str] = {}
    for row in rows:
        if getattr(row, "owner", None) == seat and not getattr(row, "token", False):
            out[str(row.ref)] = str(getattr(row, "logical_object_id", row.ref))
    return out


# ---------------------------------------------------------------------------
# 1. Plea for Power — Will of the council (time / knowledge)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PleaForPowerWillOfTheCouncilChoiceHandler:
    requires_round_responder: bool = True
    operation: str = PLEA_FOR_POWER_OP
    handler_id: str = PLEA_FOR_POWER_HANDLER_ID
    schema_version: int = 1
    family: str = "vote.will_of_the_council"
    rule_references: tuple[str, ...] = ("500.7", "608.2c", "701.38")
    capability_dependencies: tuple[str, ...] = (
        PLEA_FOR_POWER_CAPABILITY,
        *PLEA_FOR_POWER_DEPS,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_16_version",
        "controller",
        "player",
        "stack_ref",
        "_order",
        "_ballots",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "voter", "ballots", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "PleaForPowerVoteNoopIntent",
        "PleaForPowerExtraTurnIntent",
        "PleaForPowerDrawIntent",
    )
    replay_fixture: str = "tests.test_p2_sb_76.P2Sb76PleaForPowerTests.test_plea_for_power_time_wins_extra_turn_p2_sb_76"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_76",)

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        del effect
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_16_version") != 1:
            raise SemanticChoiceError("Plea for Power effect version is invalid")
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        active_seats = tuple(str(s) for s in context.query.active_seats)
        raw_order = effect.get("_order")
        order = tuple(str(s) for s in raw_order) if raw_order else apnap_order(active_seats, controller)
        ballots = tuple((str(s), str(v)) for s, v in (effect.get("_ballots") or ()))

        if not order or controller not in active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    "p2_b3_16_version": 1,
                    "controller": controller,
                    "player": controller,
                    "stack_ref": stack_ref,
                    "_order": order,
                    "_ballots": ballots,
                }),
                preparation_intents=(PleaForPowerVoteNoopIntent(actor=controller, stack_ref=stack_ref),),
                auto_continue=AutoContinue(reason="No active voters available for Plea for Power."),
            )

        if len(ballots) >= len(order):
            raise SemanticChoiceError("All players have already voted for Plea for Power")

        next_voter = order[len(ballots)]
        if context.actor != next_voter:
            raise SemanticChoiceError(f"Expected voter {next_voter!r}, got {context.actor!r}")

        continuation = FrozenMap({
            "op": self.operation,
            "p2_b3_16_version": 1,
            "controller": controller,
            "player": next_voter,
            "stack_ref": stack_ref,
            "_order": order,
            "_ballots": ballots,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{PLEA_FOR_POWER_NAME} — Will of the council: vote for time or knowledge.",
                choice=ScalarChoice(
                    field_name="vote",
                    legal_values=PLEA_FOR_POWER_VOTE_OPTIONS,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "card_name": PLEA_FOR_POWER_NAME,
                    "stack": stack_ref,
                    "operation": self.operation,
                    "voter": next_voter,
                    "ballots": [list(b) for b in ballots],
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        if effect.get("p2_b3_16_version") != 1:
            raise SemanticChoiceError("Plea for Power continuation is invalid")
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])
        order = tuple(str(s) for s in effect["_order"])
        ballots = tuple((str(s), str(v)) for s, v in effect["_ballots"])
        voter = order[len(ballots)]
        choice_val = _extract_vote_value(response, PLEA_FOR_POWER_VOTE_OPTIONS, PLEA_FOR_POWER_NAME)
        updated_ballots = (*ballots, (voter, choice_val))

        if len(updated_ballots) < len(order):
            next_voter = order[len(updated_ballots)]
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_16_version": 1,
                "controller": controller,
                "player": next_voter,
                "stack_ref": stack_ref,
                "_order": order,
                "_ballots": updated_ballots,
            })
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))

        counts = tally_plea_votes(updated_ballots)
        if plea_outcome(updated_ballots) == "time":
            return SemanticChoiceCompletion(
                intents=(
                    PleaForPowerExtraTurnIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        time_votes=counts["time"],
                        knowledge_votes=counts["knowledge"],
                        ballots=updated_ballots,
                        reason=PLEA_FOR_POWER_NAME,
                    ),
                ),
            )
        return SemanticChoiceCompletion(
            intents=(
                PleaForPowerDrawIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    time_votes=counts["time"],
                    knowledge_votes=counts["knowledge"],
                    ballots=updated_ballots,
                    count=3,
                    reason=PLEA_FOR_POWER_NAME,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Sail into the West — Will of the council (return / embark)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SailIntoTheWestWillOfTheCouncilChoiceHandler:
    requires_round_responder: bool = True
    operation: str = SAIL_INTO_THE_WEST_OP
    handler_id: str = SAIL_INTO_THE_WEST_HANDLER_ID
    schema_version: int = 1
    family: str = "vote.will_of_the_council"
    rule_references: tuple[str, ...] = ("404.1", "608.2c", "701.8", "701.38")
    capability_dependencies: tuple[str, ...] = (
        SAIL_INTO_THE_WEST_CAPABILITY,
        *SAIL_INTO_THE_WEST_DEPS,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_16_version",
        "controller",
        "player",
        "stack_ref",
        "source_object_id",
        "_stage",
        "_order",
        "_ballots",
        "_index",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "stage", "voter", "ballots", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "SailVoteNoopIntent",
        "SailReturnGraveyardIntent",
        "SailExileSelfIntent",
        "SailEmbarkChoiceIntent",
    )
    replay_fixture: str = "tests.test_p2_sb_76.P2Sb76SailIntoTheWestTests.test_sail_return_wins_returns_cards_and_exiles_self_p2_sb_76"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_76",)

    def describe(self, effect: Mapping[str, Any] | None = None) -> dict[str, Any]:
        del effect
        return {
            "handler_id": self.handler_id,
            "operation": self.operation,
            "schema_version": self.schema_version,
            "capability_dependencies": list(self.capability_dependencies),
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_16_version") != 1:
            raise SemanticChoiceError("Sail into the West effect version is invalid")
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        source_object_id = str(effect.get("source_object_id") or "")
        stage = str(effect.get("_stage") or "vote")
        active_seats = tuple(str(s) for s in context.query.active_seats)
        raw_order = effect.get("_order")
        order = tuple(str(s) for s in raw_order) if raw_order else apnap_order(active_seats, controller)
        ballots = tuple((str(s), str(v)) for s, v in (effect.get("_ballots") or ()))

        if stage == "return_choose":
            idx = int(effect.get("_index") or 0)
            if idx < 0 or idx >= len(order):
                raise SemanticChoiceError("Sail into the West return index out of range")
            seat = order[idx]
            if context.actor != seat:
                raise SemanticChoiceError(f"Expected returning player {seat!r}, got {context.actor!r}")
            candidates = _graveyard_candidates(context.query, seat)
            continuation = FrozenMap({
                "op": self.operation,
                "p2_b3_16_version": 1,
                "controller": controller,
                "player": seat,
                "stack_ref": stack_ref,
                "source_object_id": source_object_id,
                "_stage": "return_choose",
                "_order": order,
                "_ballots": ballots,
                "_index": idx,
                "_candidates": candidates,
            })
            if not candidates:
                prep_intents: list[Any] = [
                    SailReturnGraveyardIntent(
                        actor=seat,
                        selected_refs=(),
                        expected_logical_ids=(),
                        reason=SAIL_INTO_THE_WEST_NAME,
                    )
                ]
                prepend: tuple[FrozenMap, ...] = ()
                if idx + 1 < len(order):
                    next_seat = order[idx + 1]
                    prepend = (
                        FrozenMap({
                            "op": self.operation,
                            "p2_b3_16_version": 1,
                            "controller": controller,
                            "player": next_seat,
                            "stack_ref": stack_ref,
                            "source_object_id": source_object_id,
                            "_stage": "return_choose",
                            "_order": order,
                            "_ballots": ballots,
                            "_index": idx + 1,
                        }),
                    )
                else:
                    counts = tally_sail_votes(ballots)
                    prep_intents.append(
                        SailExileSelfIntent(
                            actor=controller,
                            stack_ref=stack_ref,
                            source_object_id=source_object_id or None,
                            return_votes=counts["return"],
                            embark_votes=counts["embark"],
                            ballots=ballots,
                            reason=SAIL_INTO_THE_WEST_NAME,
                        )
                    )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=continuation,
                    preparation_intents=tuple(prep_intents),
                    auto_continue=AutoContinue(
                        reason=f"{seat} has no cards in graveyard to return.",
                        prepend_effects=prepend,
                    ),
                )
            legal_refs = tuple(sorted(candidates))
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SAIL_INTO_THE_WEST_NAME}: Return up to two cards "
                        "from your graveyard to your hand."
                    ),
                    choice=ObjectChoice(
                        field_name="cards",
                        legal_refs=legal_refs,
                        zones=("graveyard",),
                        minimum=0,
                        maximum=min(2, len(legal_refs)),
                        optional=True,
                        visibility="public",
                    ),
                    public_context=FrozenMap({
                        "card_name": SAIL_INTO_THE_WEST_NAME,
                        "stack": stack_ref,
                        "stage": "return_choose",
                        "player": seat,
                        "ballots": [list(b) for b in ballots],
                    }),
                ),
                continuation_effect=continuation,
            )

        if stage == "embark_choose":
            idx = int(effect.get("_index") or 0)
            if idx < 0 or idx >= len(order):
                raise SemanticChoiceError("Sail into the West embark index out of range")
            seat = order[idx]
            if context.actor != seat:
                raise SemanticChoiceError(f"Expected embark player {seat!r}, got {context.actor!r}")
            continuation = FrozenMap({
                "op": self.operation,
                "p2_b3_16_version": 1,
                "controller": controller,
                "player": seat,
                "stack_ref": stack_ref,
                "source_object_id": source_object_id,
                "_stage": "embark_choose",
                "_order": order,
                "_ballots": ballots,
                "_index": idx,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SAIL_INTO_THE_WEST_NAME}: Discard your hand and draw "
                        "seven cards (discard_and_draw), or decline?"
                    ),
                    choice=ScalarChoice(
                        field_name="choice",
                        legal_values=SAIL_EMBARK_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap({
                        "card_name": SAIL_INTO_THE_WEST_NAME,
                        "stack": stack_ref,
                        "stage": "embark_choose",
                        "player": seat,
                        "ballots": [list(b) for b in ballots],
                    }),
                ),
                continuation_effect=continuation,
            )

        # Default stage: "vote"
        if not order or controller not in active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": self.operation,
                    "p2_b3_16_version": 1,
                    "controller": controller,
                    "player": controller,
                    "stack_ref": stack_ref,
                    "source_object_id": source_object_id,
                    "_stage": "vote",
                    "_order": order,
                    "_ballots": ballots,
                }),
                preparation_intents=(SailVoteNoopIntent(actor=controller, stack_ref=stack_ref),),
                auto_continue=AutoContinue(reason="No active voters available for Sail into the West."),
            )

        if len(ballots) >= len(order):
            raise SemanticChoiceError("All players have already voted for Sail into the West")

        next_voter = order[len(ballots)]
        if context.actor != next_voter:
            raise SemanticChoiceError(f"Expected voter {next_voter!r}, got {context.actor!r}")

        continuation = FrozenMap({
            "op": self.operation,
            "p2_b3_16_version": 1,
            "controller": controller,
            "player": next_voter,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "_stage": "vote",
            "_order": order,
            "_ballots": ballots,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{SAIL_INTO_THE_WEST_NAME} — Will of the council: vote for return or embark.",
                choice=ScalarChoice(
                    field_name="vote",
                    legal_values=SAIL_INTO_THE_WEST_VOTE_OPTIONS,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "card_name": SAIL_INTO_THE_WEST_NAME,
                    "stack": stack_ref,
                    "operation": self.operation,
                    "stage": "vote",
                    "voter": next_voter,
                    "ballots": [list(b) for b in ballots],
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        if effect.get("p2_b3_16_version") != 1:
            raise SemanticChoiceError("Sail into the West continuation is invalid")
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])
        source_object_id = str(effect.get("source_object_id") or "")
        stage = str(effect.get("_stage") or "vote")
        order = tuple(str(s) for s in effect["_order"])
        ballots = tuple((str(s), str(v)) for s, v in effect["_ballots"])

        if stage == "return_choose":
            idx = int(effect.get("_index") or 0)
            seat = order[idx]
            candidates = effect.get("_candidates")
            if not isinstance(candidates, Mapping):
                raise SemanticChoiceError("Sail into the West return continuation missing candidates")
            raw_selected = response.get("cards", ())
            if raw_selected is None:
                raw_selected = ()
            if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 2:
                raise SemanticChoiceError("Sail into the West allows returning at most two graveyard cards")
            selected_refs: list[str] = []
            logical_ids: list[str] = []
            seen: set[str] = set()
            for ref in raw_selected:
                if type(ref) is not str or ref not in candidates or ref in seen:
                    raise SemanticChoiceError(f"Card {ref!r} is not an eligible graveyard card for {seat}")
                seen.add(ref)
                selected_refs.append(ref)
                logical_ids.append(str(candidates[ref]))

            intents: list[Any] = [
                SailReturnGraveyardIntent(
                    actor=seat,
                    selected_refs=tuple(selected_refs),
                    expected_logical_ids=tuple(logical_ids),
                    reason=SAIL_INTO_THE_WEST_NAME,
                )
            ]
            prepend: tuple[FrozenMap, ...] = ()
            if idx + 1 < len(order):
                next_seat = order[idx + 1]
                prepend = (
                    FrozenMap({
                        "op": self.operation,
                        "p2_b3_16_version": 1,
                        "controller": controller,
                        "player": next_seat,
                        "stack_ref": stack_ref,
                        "source_object_id": source_object_id,
                        "_stage": "return_choose",
                        "_order": order,
                        "_ballots": ballots,
                        "_index": idx + 1,
                    }),
                )
            else:
                counts = tally_sail_votes(ballots)
                intents.append(
                    SailExileSelfIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        source_object_id=source_object_id or None,
                        return_votes=counts["return"],
                        embark_votes=counts["embark"],
                        ballots=ballots,
                        reason=SAIL_INTO_THE_WEST_NAME,
                    )
                )
            return SemanticChoiceCompletion(intents=tuple(intents), prepend_effects=prepend)

        if stage == "embark_choose":
            idx = int(effect.get("_index") or 0)
            seat = order[idx]
            chosen = response.get("choice")
            if type(chosen) is not str or chosen not in SAIL_EMBARK_CHOICES:
                raise SemanticChoiceError(
                    f"Sail into the West embark choice must be one of {SAIL_EMBARK_CHOICES}, got {chosen!r}"
                )
            intents = (
                SailEmbarkChoiceIntent(
                    actor=seat,
                    accept=(chosen == "discard_and_draw"),
                    reason=SAIL_INTO_THE_WEST_NAME,
                ),
            )
            prepend = ()
            if idx + 1 < len(order):
                next_seat = order[idx + 1]
                prepend = (
                    FrozenMap({
                        "op": self.operation,
                        "p2_b3_16_version": 1,
                        "controller": controller,
                        "player": next_seat,
                        "stack_ref": stack_ref,
                        "source_object_id": source_object_id,
                        "_stage": "embark_choose",
                        "_order": order,
                        "_ballots": ballots,
                        "_index": idx + 1,
                    }),
                )
            return SemanticChoiceCompletion(intents=intents, prepend_effects=prepend)

        # Stage == "vote"
        voter = order[len(ballots)]
        choice_val = _extract_vote_value(response, SAIL_INTO_THE_WEST_VOTE_OPTIONS, SAIL_INTO_THE_WEST_NAME)
        updated_ballots = (*ballots, (voter, choice_val))

        if len(updated_ballots) < len(order):
            next_voter = order[len(updated_ballots)]
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_16_version": 1,
                "controller": controller,
                "player": next_voter,
                "stack_ref": stack_ref,
                "source_object_id": source_object_id,
                "_stage": "vote",
                "_order": order,
                "_ballots": updated_ballots,
            })
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))

        next_stage = "return_choose" if sail_outcome(updated_ballots) == "return" else "embark_choose"
        first_actor = order[0]
        next_effect = FrozenMap({
            "op": self.operation,
            "p2_b3_16_version": 1,
            "controller": controller,
            "player": first_actor,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "_stage": next_stage,
            "_order": order,
            "_ballots": updated_ballots,
            "_index": 0,
        })
        return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))


P2_B3_16_CHOICE_HANDLERS: tuple[Any, ...] = (
    PleaForPowerWillOfTheCouncilChoiceHandler(),
    SailIntoTheWestWillOfTheCouncilChoiceHandler(),
)

__all__ = [
    "P2_B3_16_CHOICE_HANDLERS",
    "PleaForPowerWillOfTheCouncilChoiceHandler",
    "SailIntoTheWestWillOfTheCouncilChoiceHandler",
]
