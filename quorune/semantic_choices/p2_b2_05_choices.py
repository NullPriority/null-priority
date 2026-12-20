"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-20`` (``p2-b2-05``).

1. ``MissionBriefingChoiceHandler`` — After ``surveil 2`` commits, choose an instant
   or sorcery card in your graveyard (untargeted). Emits ``MissionBriefingGrantIntent``
   to grant paid casting permission this turn with an exile-instead-of-graveyard rider.
2. ``MobVerdictSecretCouncilChoiceHandler`` — Secret council voting: each active player
   secretly votes for another active player (no self-votes, no abstaining). Votes are
   stored exclusively in server-side continuation state (never in ``public_context``) until
   every active seat has voted, then simultaneously revealed via ``RecordChoiceIntent``.
   Deals 2 damage to each opponent and each creature they control per vote that opponent
   received, and draws 1 card per vote the controller received.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import (
    PermanentControllerRelation,
    PermanentDamageGroup,
    TargetPlayerDamageGroup,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.p2_b2_05_runtime import (
    MISSION_BRIEFING_HANDLER_ID,
    MISSION_BRIEFING_NAME,
    MISSION_BRIEFING_OP,
    MISSION_BRIEFING_RUNTIME_DEPS,
    MOB_VERDICT_HANDLER_ID,
    MOB_VERDICT_OP,
    MOB_VERDICT_REVEAL_EVENT,
    MOB_VERDICT_RUNTIME_DEPS,
    MissionBriefingGrantIntent,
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


# ---------------------------------------------------------------------------
# 1. Mission Briefing — choose instant or sorcery in own graveyard
# ---------------------------------------------------------------------------

def _eligible_mission_briefing_cards(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        if row.owner != player or getattr(row, "token", False):
            continue
        types = {str(t).casefold() for t in row.types}
        if "instant" in types or "sorcery" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MissionBriefingChoiceHandler:
    operation: str = MISSION_BRIEFING_OP
    handler_id: str = MISSION_BRIEFING_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "601.3", "608.2c", "614.6", "701.25")
    capability_dependencies: tuple[str, ...] = MISSION_BRIEFING_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_05_version",
        "player",
        "types_any",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "MissionBriefingGrantIntent(LOYALTY_GRAVEYARD_CAST_FIELD)",
    )
    replay_fixture: str = "mission-briefing"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_20",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            effect.get("p2_b2_05_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Mission Briefing effect is malformed")
        candidates = _eligible_mission_briefing_cards(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No instant or sorcery card in your graveyard to choose for Mission Briefing.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose an instant or sorcery card in your graveyard. You may cast it this turn. "
                    "If that spell would be put into your graveyard, exile it instead."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"source": MISSION_BRIEFING_NAME}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b2_05_version") != 1
            or type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Mission Briefing continuation is invalid")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one instant or sorcery card in your graveyard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not an eligible instant or sorcery in your graveyard")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or getattr(row, "token", False)
            or row.logical_object_id != expected_logical
            or not ({"instant", "sorcery"} & {str(t).casefold() for t in row.types})
        ):
            return SemanticChoiceCompletion()
        intent = MissionBriefingGrantIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            source_label=MISSION_BRIEFING_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Mob Verdict — Secret council voting
# ---------------------------------------------------------------------------

def _mob_verdict_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, int, int, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    caster = effect.get("_caster", effect.get("player"))
    damage_per_vote = effect.get("damage_per_vote", 2)
    draw_per_vote = effect.get("draw_per_vote", 1)
    if (
        effect.get("p2_b2_05_version") != 1
        or type(caster) is not str
        or caster not in query.active_seats
        or type(damage_per_vote) is not int
        or damage_per_vote < 1
        or type(draw_per_vote) is not int
        or draw_per_vote < 1
    ):
        raise SemanticChoiceError("Mob Verdict effect is malformed")
    raw_order = effect.get("_order")
    if raw_order is None:
        order = tuple(query.apnap_order)
    else:
        if (
            not isinstance(raw_order, (list, tuple))
            or any(type(seat) is not str or not seat for seat in raw_order)
            or len(set(raw_order)) != len(raw_order)
        ):
            raise SemanticChoiceError("Mob Verdict voter order is malformed")
        order = tuple(raw_order)
    raw_votes = effect.get("_votes", ())
    if not isinstance(raw_votes, (list, tuple)):
        raise SemanticChoiceError("Mob Verdict votes are malformed")
    votes: list[tuple[str, str]] = []
    seen_voters: set[str] = set()
    for row in raw_votes:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[0] not in order
            or row[1] not in order
            or row[0] == row[1]
            or row[0] in seen_voters
        ):
            raise SemanticChoiceError("Mob Verdict vote record is malformed")
        seen_voters.add(row[0])
        votes.append((row[0], row[1]))
    active = set(query.active_seats)
    next_voter = next((seat for seat in order if seat in active and seat not in seen_voters), None)
    return caster, damage_per_vote, draw_per_vote, order, tuple(votes), next_voter


def _mob_verdict_legal_targets(order: tuple[str, ...], active: set[str], voter: str) -> tuple[str, ...]:
    return tuple(seat for seat in order if seat in active and seat != voter)


def _mob_verdict_resolution_effects(
    *,
    caster: str,
    order: tuple[str, ...],
    votes: tuple[tuple[str, str], ...],
    damage_per_vote: int,
    draw_per_vote: int,
    active: set[str],
) -> tuple[tuple[tuple[str, int], ...], tuple[FrozenMap, ...]]:
    counts_map: dict[str, int] = {seat: 0 for seat in order}
    for _, target in votes:
        counts_map[target] = counts_map.get(target, 0) + 1
    counts = tuple((seat, counts_map[seat]) for seat in order)

    creature_query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    prepend: list[FrozenMap] = []
    for seat in order:
        if seat == caster or seat not in active:
            continue
        received = counts_map.get(seat, 0)
        if received <= 0:
            continue
        groups = (
            TargetPlayerDamageGroup(
                target=seat,
                schema_version=1,
                allow_controller=False,
            ).to_dict(),
            PermanentDamageGroup(
                query=creature_query,
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller=seat,
            ).to_dict(),
        )
        for _ in range(received):
            prepend.append(
                FrozenMap(
                    {
                        "op": "damage_fixed_set",
                        "source": "$source",
                        "amount": damage_per_vote,
                        "groups": groups,
                    }
                )
            )
    caster_votes = counts_map.get(caster, 0)
    if caster_votes > 0:
        prepend.append(
            FrozenMap(
                {
                    "op": "draw",
                    "player": caster,
                    "count": caster_votes * draw_per_vote,
                }
            )
        )
    return counts, tuple(prepend)


@dataclass(frozen=True, slots=True)
class MobVerdictSecretCouncilChoiceHandler:
    operation: str = MOB_VERDICT_OP
    handler_id: str = MOB_VERDICT_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "120.1", "120.2", "121.1", "608.2c")
    capability_dependencies: tuple[str, ...] = MOB_VERDICT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_05_version",
        "player",
        "damage_per_vote",
        "draw_per_vote",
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
        "damage_fixed_set",
        "draw",
    )
    replay_fixture: str = "mob-verdict"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_20",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, damage_per_vote, draw_per_vote, order, votes, next_voter = _mob_verdict_state(
            effect, context.query
        )
        active = set(context.query.active_seats)
        active_order = tuple(seat for seat in order if seat in active)
        if len(active_order) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other player is active to vote for during Mob Verdict.",
                ),
            )
        if next_voter is None:
            counts, prepend = _mob_verdict_resolution_effects(
                caster=caster,
                order=order,
                votes=votes,
                damage_per_vote=damage_per_vote,
                draw_per_vote=draw_per_vote,
                active=active,
            )
            reveal = RecordChoiceIntent(
                actor=caster,
                event_code=MOB_VERDICT_REVEAL_EVENT,
                message=self._reveal_summary(votes),
                details=FrozenMap({"votes": votes, "counts": counts}),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(reveal,),
                auto_continue=AutoContinue(
                    reason="All secret council votes for Mob Verdict have been revealed.",
                    prepend_effects=prepend,
                ),
            )
        legal_targets = _mob_verdict_legal_targets(order, active, next_voter)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other player is active to vote for during Mob Verdict.",
                ),
            )
        continuation = FrozenMap(
            {
                "op": MOB_VERDICT_OP,
                "p2_b2_05_version": 1,
                "player": next_voter,
                "damage_per_vote": damage_per_vote,
                "draw_per_vote": draw_per_vote,
                "_caster": caster,
                "_order": order,
                "_votes": votes,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secret council — Secretly vote for another player (you cannot abstain or vote for yourself).",
                choice=ScalarChoice(
                    field_name="voted_player",
                    legal_values=legal_targets,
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
        caster, damage_per_vote, draw_per_vote, order, votes, next_voter = _mob_verdict_state(
            continuation.effect, query
        )
        if next_voter is None:
            raise SemanticChoiceError("All Mob Verdict votes have already been cast")
        if set(response) - {"voted_player", "action_id", "action", "choice_schema"}:
            raise SemanticChoiceError("Unexpected fields in Mob Verdict vote response")
        if response.get("action", "choose") != "choose":
            raise SemanticChoiceError("Players cannot abstain from Mob Verdict")
        voted = response.get("voted_player")
        active = set(query.active_seats)
        legal_targets = _mob_verdict_legal_targets(order, active, next_voter)
        if type(voted) is not str or voted not in legal_targets:
            raise SemanticChoiceError(
                f"Player {next_voter!r} must vote for another active player (got {voted!r})"
            )
        updated_votes = (*votes, (next_voter, voted))
        voted_seats = {seat for seat, _ in updated_votes}
        remaining = next((seat for seat in order if seat in active and seat not in voted_seats), None)
        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": MOB_VERDICT_OP,
                    "p2_b2_05_version": 1,
                    "player": remaining,
                    "damage_per_vote": damage_per_vote,
                    "draw_per_vote": draw_per_vote,
                    "_caster": caster,
                    "_order": order,
                    "_votes": updated_votes,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        counts, prepend = _mob_verdict_resolution_effects(
            caster=caster,
            order=order,
            votes=updated_votes,
            damage_per_vote=damage_per_vote,
            draw_per_vote=draw_per_vote,
            active=active,
        )
        reveal = RecordChoiceIntent(
            actor=caster,
            event_code=MOB_VERDICT_REVEAL_EVENT,
            message=self._reveal_summary(updated_votes),
            details=FrozenMap({"votes": updated_votes, "counts": counts}),
        )
        return SemanticChoiceCompletion(
            intents=(reveal,),
            prepend_effects=prepend,
        )

    @staticmethod
    def _reveal_summary(votes: tuple[tuple[str, str], ...]) -> str:
        parts = ", ".join(f"{voter} voted for {target}" for voter, target in votes)
        return f"Mob Verdict votes revealed: {parts}."


__all__ = [
    "MissionBriefingChoiceHandler",
    "MobVerdictSecretCouncilChoiceHandler",
]
