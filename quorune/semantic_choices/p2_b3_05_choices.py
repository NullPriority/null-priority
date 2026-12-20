"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-65`` (``p2-b3-05``).

1. ``TraverseEternityDrawChoiceHandler`` — Auto-continues at resolution time
   and prepends a CR 121 ``draw`` effect equal to the greatest mana value among
   historic permanents controlled by the caster (computed in
   ``bind_p2_b3_05_effect``).
2. ``TruthOrConsequencesSecretCouncilChoiceHandler`` — Secret council voting:
   each active player secretly votes for ``"truth"`` or ``"consequences"``.
   Votes are kept strictly in server-side continuation state (never in
   ``public_context``) until every active seat has voted, then simultaneously
   revealed via ``RecordChoiceIntent``. Prepends ``draw`` equal to ``truth``
   votes followed by ``TruthOrConsequencesRandomDamageChoiceHandler``.
3. ``TruthOrConsequencesRandomDamageChoiceHandler`` — Auto-continues after the
   draws complete, records the deterministically chosen random active opponent
   via ``RecordChoiceIntent``, and prepends ``damage_fixed_set`` dealing
   ``3 * consequences_votes`` damage to that opponent when positive.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import TargetPlayerDamageGroup
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.p2_b3_05_runtime import (
    TRAVERSE_ETERNITY_DEPS,
    TRAVERSE_ETERNITY_HANDLER_ID,
    TRAVERSE_ETERNITY_OP,
    TRUTH_OR_CONSEQUENCES_CHOICES,
    TRUTH_OR_CONSEQUENCES_DEPS,
    TRUTH_OR_CONSEQUENCES_HANDLER_ID,
    TRUTH_OR_CONSEQUENCES_OP,
    TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_HANDLER_ID,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
    TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Traverse Eternity — draw equal to greatest historic permanent MV
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TraverseEternityDrawChoiceHandler:
    operation: str = TRAVERSE_ETERNITY_OP
    handler_id: str = TRAVERSE_ETERNITY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("121.1", "202.3e", "608.2c", "608.2h", "700.6")
    capability_dependencies: tuple[str, ...] = TRAVERSE_ETERNITY_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_05_version",
        "player",
        "draw_count",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("draw",)
    replay_fixture: str = "traverse-eternity"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_65",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        draw_count = effect.get("draw_count")
        if (
            effect.get("p2_b3_05_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(draw_count) is not int
            or draw_count < 0
        ):
            raise SemanticChoiceError("Traverse Eternity effect is malformed")
        if draw_count == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No historic permanents with mana value > 0 controlled for Traverse Eternity.",
                ),
            )
        prepend = (
            FrozenMap(
                {
                    "op": "draw",
                    "player": player,
                    "count": draw_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(
                reason=f"Traverse Eternity draws {draw_count} card(s).",
                prepend_effects=prepend,
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Traverse Eternity does not accept a player choice response")


# ---------------------------------------------------------------------------
# 2. Truth or Consequences — Secret council voting
# ---------------------------------------------------------------------------

def _truth_or_consequences_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, int, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    caster = effect.get("_caster", effect.get("player"))
    damage_per_consequences = effect.get("damage_per_consequences", 3)
    if (
        effect.get("p2_b3_05_version") != 1
        or type(caster) is not str
        or caster not in query.active_seats
        or type(damage_per_consequences) is not int
        or damage_per_consequences < 1
    ):
        raise SemanticChoiceError("Truth or Consequences effect is malformed")
    raw_order = effect.get("_order")
    if raw_order is None:
        order = tuple(query.apnap_order)
    else:
        if (
            not isinstance(raw_order, (list, tuple))
            or any(type(seat) is not str or not seat for seat in raw_order)
            or len(set(raw_order)) != len(raw_order)
        ):
            raise SemanticChoiceError("Truth or Consequences voter order is malformed")
        order = tuple(raw_order)
    raw_votes = effect.get("_votes", ())
    if not isinstance(raw_votes, (list, tuple)):
        raise SemanticChoiceError("Truth or Consequences votes are malformed")
    votes: list[tuple[str, str]] = []
    seen_voters: set[str] = set()
    for row in raw_votes:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[0] not in order
            or row[1] not in TRUTH_OR_CONSEQUENCES_CHOICES
            or row[0] in seen_voters
        ):
            raise SemanticChoiceError("Truth or Consequences vote record is malformed")
        seen_voters.add(row[0])
        votes.append((row[0], row[1]))
    active = set(query.active_seats)
    next_voter = next((seat for seat in order if seat in active and seat not in seen_voters), None)
    return caster, damage_per_consequences, order, tuple(votes), next_voter


def _truth_or_consequences_resolution_effects(
    *,
    caster: str,
    votes: tuple[tuple[str, str], ...],
    damage_per_consequences: int,
) -> tuple[int, int, tuple[FrozenMap, ...]]:
    truth_count = sum(1 for _, choice in votes if choice == "truth")
    consequences_count = sum(1 for _, choice in votes if choice == "consequences")
    prepend: list[FrozenMap] = []
    if truth_count > 0:
        prepend.append(
            FrozenMap(
                {
                    "op": "draw",
                    "player": caster,
                    "count": truth_count,
                }
            )
        )
    prepend.append(
        FrozenMap(
            {
                "op": TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
                "p2_b3_05_version": 1,
                "player": caster,
                "consequences_votes": consequences_count,
                "damage_per_consequences": damage_per_consequences,
            }
        )
    )
    return truth_count, consequences_count, tuple(prepend)


@dataclass(frozen=True, slots=True)
class TruthOrConsequencesSecretCouncilChoiceHandler:
    operation: str = TRUTH_OR_CONSEQUENCES_OP
    handler_id: str = TRUTH_OR_CONSEQUENCES_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "120.1", "120.2", "121.1", "608.2c")
    capability_dependencies: tuple[str, ...] = TRUTH_OR_CONSEQUENCES_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_05_version",
        "player",
        "damage_per_consequences",
        "_caster",
        "_order",
        "_votes",
    )
    private_data: tuple[str, ...] = ("_votes",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "voter",
        "voter_count",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(votes_revealed)",
        "draw",
        "damage_fixed_set",
    )
    replay_fixture: str = "truth-or-consequences"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_65",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, damage_per_consequences, order, votes, next_voter = _truth_or_consequences_state(
            effect, context.query
        )
        active = set(context.query.active_seats)
        active_order = tuple(seat for seat in order if seat in active)
        if next_voter is None:
            truth_count, consequences_count, prepend = _truth_or_consequences_resolution_effects(
                caster=caster,
                votes=votes,
                damage_per_consequences=damage_per_consequences,
            )
            reveal = RecordChoiceIntent(
                actor=caster,
                event_code=TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
                message=self._reveal_summary(votes),
                details=FrozenMap(
                    {
                        "votes": votes,
                        "truth_votes": truth_count,
                        "consequences_votes": consequences_count,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(reveal,),
                auto_continue=AutoContinue(
                    reason="All secret council votes for Truth or Consequences have been revealed.",
                    prepend_effects=prepend,
                ),
            )
        continuation = FrozenMap(
            {
                "op": TRUTH_OR_CONSEQUENCES_OP,
                "p2_b3_05_version": 1,
                "player": next_voter,
                "damage_per_consequences": damage_per_consequences,
                "_caster": caster,
                "_order": order,
                "_votes": votes,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secret council — Secretly vote for truth or consequences.",
                choice=ScalarChoice(
                    field_name="vote",
                    legal_values=TRUTH_OR_CONSEQUENCES_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "voter": next_voter,
                        "voter_count": len(active_order),
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        caster, damage_per_consequences, order, votes, next_voter = _truth_or_consequences_state(
            continuation.effect, query
        )
        if next_voter is None:
            raise SemanticChoiceError("All Truth or Consequences votes have already been cast")
        if set(response) - {"vote", "action_id", "action", "choice_schema"}:
            raise SemanticChoiceError("Unexpected fields in Truth or Consequences vote response")
        if response.get("action", "choose") != "choose":
            raise SemanticChoiceError("Players cannot abstain from Truth or Consequences")
        voted = response.get("vote")
        if type(voted) is not str or voted not in TRUTH_OR_CONSEQUENCES_CHOICES:
            raise SemanticChoiceError(
                f"Player {next_voter!r} must vote for 'truth' or 'consequences' (got {voted!r})"
            )
        updated_votes = (*votes, (next_voter, voted))
        voted_seats = {seat for seat, _ in updated_votes}
        active = set(query.active_seats)
        remaining = next((seat for seat in order if seat in active and seat not in voted_seats), None)
        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": TRUTH_OR_CONSEQUENCES_OP,
                    "p2_b3_05_version": 1,
                    "player": remaining,
                    "damage_per_consequences": damage_per_consequences,
                    "_caster": caster,
                    "_order": order,
                    "_votes": updated_votes,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        truth_count, consequences_count, prepend = _truth_or_consequences_resolution_effects(
            caster=caster,
            votes=updated_votes,
            damage_per_consequences=damage_per_consequences,
        )
        reveal = RecordChoiceIntent(
            actor=caster,
            event_code=TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
            message=self._reveal_summary(updated_votes),
            details=FrozenMap(
                {
                    "votes": updated_votes,
                    "truth_votes": truth_count,
                    "consequences_votes": consequences_count,
                }
            ),
        )
        return SemanticChoiceCompletion(
            intents=(reveal,),
            prepend_effects=prepend,
        )

    @staticmethod
    def _reveal_summary(votes: tuple[tuple[str, str], ...]) -> str:
        parts = ", ".join(f"{voter} voted for {choice}" for voter, choice in votes)
        return f"Truth or Consequences votes revealed: {parts}."


# ---------------------------------------------------------------------------
# 3. Truth or Consequences — Random opponent damage follow-up
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TruthOrConsequencesRandomDamageChoiceHandler:
    operation: str = TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP
    handler_id: str = TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.1", "120.2", "608.2c")
    capability_dependencies: tuple[str, ...] = ("damage.batch.fixed_set",)
    continuation_fields: tuple[str, ...] = (
        "p2_b3_05_version",
        "player",
        "consequences_votes",
        "damage_per_consequences",
        "chosen_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(opponent_chosen)",
        "damage_fixed_set",
    )
    replay_fixture: str = "truth-or-consequences"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_65",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        consequences_votes = effect.get("consequences_votes")
        damage_per_consequences = effect.get("damage_per_consequences")
        chosen_opponent = effect.get("chosen_opponent")
        if (
            effect.get("p2_b3_05_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(consequences_votes) is not int
            or consequences_votes < 0
            or type(damage_per_consequences) is not int
            or damage_per_consequences < 1
            or (chosen_opponent is not None and type(chosen_opponent) is not str)
        ):
            raise SemanticChoiceError("Truth or Consequences random damage effect is malformed")
        if chosen_opponent is None or chosen_opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No active opponent available for Truth or Consequences.",
                ),
            )
        total_damage = consequences_votes * damage_per_consequences
        chosen_intent = RecordChoiceIntent(
            actor=player,
            event_code=TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
            message=(
                f"Truth or Consequences chose opponent {chosen_opponent} at random "
                f"({total_damage} damage)."
            ),
            details=FrozenMap(
                {
                    "opponent": chosen_opponent,
                    "consequences_votes": consequences_votes,
                    "damage": total_damage,
                }
            ),
        )
        prepend: tuple[FrozenMap, ...] = ()
        if total_damage > 0:
            prepend = (
                FrozenMap(
                    {
                        "op": "damage_fixed_set",
                        "source": "$source",
                        "amount": total_damage,
                        "groups": (
                            TargetPlayerDamageGroup(
                                target=chosen_opponent,
                                schema_version=1,
                                allow_controller=False,
                            ).to_dict(),
                        ),
                    }
                ),
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(chosen_intent,),
            auto_continue=AutoContinue(
                reason=f"Truth or Consequences deals {total_damage} damage to {chosen_opponent}.",
                prepend_effects=prepend,
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Truth or Consequences random damage does not accept a player choice response"
        )


P2_B3_05_CHOICE_HANDLERS = (
    TraverseEternityDrawChoiceHandler(),
    TruthOrConsequencesSecretCouncilChoiceHandler(),
    TruthOrConsequencesRandomDamageChoiceHandler(),
)

__all__ = [
    "P2_B3_05_CHOICE_HANDLERS",
    "TraverseEternityDrawChoiceHandler",
    "TruthOrConsequencesRandomDamageChoiceHandler",
    "TruthOrConsequencesSecretCouncilChoiceHandler",
]
